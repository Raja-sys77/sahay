"""board/vision/trt_runner.py - TensorRT engine runner using cuda-python's driver API.

JetPack 6.2 ships CUDA 12.6. The board's cuda-python 13 *runtime* API refuses to run
there (cudaErrorInsufficientDriver), but its *driver* API (cuda.bindings.driver) works,
so device buffers and the stream are managed through the driver API on the device's
primary context, which is the same context TensorRT uses. pycuda is not required.

Any failure raises TrtUnavailableError. Callers must not fall back to another backend
on their own: a fallback is an explicit config choice (``backend: onnxruntime``).
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Tuple

import numpy as np

logger = logging.getLogger("vision.trt_runner")


class TrtUnavailableError(RuntimeError):
    """TensorRT engine could not be loaded or run."""


def _driver() -> Any:
    try:
        from cuda.bindings import driver  # type: ignore
    except ImportError:
        try:
            from cuda import cuda as driver  # type: ignore  # cuda-python 12.x layout
        except ImportError as exc:
            raise TrtUnavailableError(f"cuda-python is not installed: {exc}") from exc
    return driver


def _check(driver: Any, result: Any, what: str) -> Any:
    """Unpack a cuda-python driver call result, raising on any CUresult error."""
    if isinstance(result, tuple):
        err, rest = result[0], result[1:]
    else:
        err, rest = result, ()
    if err != driver.CUresult.CUDA_SUCCESS:
        raise TrtUnavailableError(f"{what} failed: {err}")
    if not rest:
        return None
    return rest[0] if len(rest) == 1 else rest


class TrtRunner:
    """Load one serialized TensorRT engine with static shapes and run it synchronously."""

    def __init__(self, engine_path: str):
        self.engine_path = engine_path
        if not engine_path or not os.path.exists(engine_path):
            raise TrtUnavailableError(f"TensorRT engine not found: {engine_path!r}")
        try:
            import tensorrt as trt  # type: ignore
        except ImportError as exc:
            raise TrtUnavailableError(f"tensorrt is not installed: {exc}") from exc

        self._trt = trt
        self._cu = _driver()
        cu = self._cu
        self._ptrs: Dict[str, Any] = {}
        self._closed = False
        self._stream: Any = None
        self._device: Any = None
        self._ctx: Any = None

        _check(cu, cu.cuInit(0), "cuInit")
        self._device = _check(cu, cu.cuDeviceGet(0), "cuDeviceGet")
        self._ctx = _check(cu, cu.cuDevicePrimaryCtxRetain(self._device), "cuDevicePrimaryCtxRetain")
        try:
            _check(cu, cu.cuCtxSetCurrent(self._ctx), "cuCtxSetCurrent")

            runtime = trt.Runtime(trt.Logger(trt.Logger.WARNING))
            with open(engine_path, "rb") as f:
                self._engine = runtime.deserialize_cuda_engine(f.read())
            if self._engine is None:
                raise TrtUnavailableError(f"Failed to deserialize TensorRT engine: {engine_path}")
            self._context = self._engine.create_execution_context()
            if self._context is None:
                raise TrtUnavailableError("Failed to create TensorRT execution context")

            self.inputs: List[str] = []
            self.outputs: List[str] = []
            self._host: Dict[str, np.ndarray] = {}
            for i in range(self._engine.num_io_tensors):
                name = self._engine.get_tensor_name(i)
                shape: Tuple[int, ...] = tuple(int(d) for d in self._engine.get_tensor_shape(name))
                if any(d < 0 for d in shape):
                    raise TrtUnavailableError(
                        f"Tensor {name!r} has a dynamic shape {shape}; rebuild the engine with static shapes"
                    )
                dtype = np.dtype(trt.nptype(self._engine.get_tensor_dtype(name)))
                self._host[name] = np.empty(shape, dtype=dtype)
                self._ptrs[name] = _check(cu, cu.cuMemAlloc(self._host[name].nbytes), f"cuMemAlloc({name})")
                if not self._context.set_tensor_address(name, int(self._ptrs[name])):
                    raise TrtUnavailableError(f"set_tensor_address failed for {name!r}")
                if self._engine.get_tensor_mode(name) == trt.TensorIOMode.INPUT:
                    self.inputs.append(name)
                else:
                    self.outputs.append(name)
            if len(self.inputs) != 1 or not self.outputs:
                raise TrtUnavailableError(
                    f"Expected exactly 1 input and >=1 output, got inputs={self.inputs} outputs={self.outputs}"
                )
            self._stream = _check(cu, cu.cuStreamCreate(0), "cuStreamCreate")
        except Exception:
            self.close()
            raise
        logger.info(
            "TensorRT engine loaded: %s input=%s%s outputs=%s",
            engine_path,
            self.inputs[0],
            self.input_shape,
            {n: tuple(self._host[n].shape) for n in self.outputs},
        )

    @property
    def input_shape(self) -> Tuple[int, ...]:
        return tuple(self._host[self.inputs[0]].shape)

    def infer(self, x: np.ndarray) -> np.ndarray:
        """Run the engine on one input tensor and return a copy of the first output."""
        if self._closed:
            raise TrtUnavailableError("TrtRunner.infer() called after close()")
        cu = self._cu
        name_in = self.inputs[0]
        host_in = self._host[name_in]
        if tuple(x.shape) != host_in.shape:
            raise TrtUnavailableError(f"Input shape {tuple(x.shape)} != engine input {host_in.shape}")
        np.copyto(host_in, x, casting="same_kind")
        _check(cu, cu.cuCtxSetCurrent(self._ctx), "cuCtxSetCurrent")
        _check(cu, cu.cuMemcpyHtoDAsync(self._ptrs[name_in], host_in.ctypes.data, host_in.nbytes, self._stream),
               "cuMemcpyHtoDAsync")
        if not self._context.execute_async_v3(int(self._stream)):
            raise TrtUnavailableError("execute_async_v3 returned False")
        for name in self.outputs:
            out = self._host[name]
            _check(cu, cu.cuMemcpyDtoHAsync(out.ctypes.data, self._ptrs[name], out.nbytes, self._stream),
                   "cuMemcpyDtoHAsync")
        _check(cu, cu.cuStreamSynchronize(self._stream), "cuStreamSynchronize")
        return self._host[self.outputs[0]].copy()

    def close(self) -> None:
        """Free device buffers, the stream and the primary-context reference. Never raises;
        failures are logged so a leak is visible."""
        cu = self._cu
        self._closed = True

        def _log(result: Any, what: str) -> None:
            err = result[0] if isinstance(result, tuple) else result
            if err != cu.CUresult.CUDA_SUCCESS:
                logger.error("TrtRunner.close: %s failed: %s", what, err)

        if self._ctx is not None:
            _log(cu.cuCtxSetCurrent(self._ctx), "cuCtxSetCurrent")
        for name, ptr in list(self._ptrs.items()):
            _log(cu.cuMemFree(ptr), f"cuMemFree({name})")
        self._ptrs.clear()
        if self._stream is not None:
            _log(cu.cuStreamDestroy(self._stream), "cuStreamDestroy")
            self._stream = None
        self._context = None
        self._engine = None
        if self._ctx is not None:
            _log(cu.cuDevicePrimaryCtxRelease(self._device), "cuDevicePrimaryCtxRelease")
            self._ctx = None
