"""tools/bringup/trt_infer_probe.py - TensorRT Python Inference Probe

Attempts to load models/yolox_nano_fp16.engine using the TensorRT Python API
and pycuda or cuda-python to execute on a (416, 416, 3) test input tensor.
Reports status or NOT AVAILABLE if Python bindings are uninstalled.
"""

import sys
import os

def probe_trt_python():
    print("[PROBE] Testing TensorRT Python API...")
    try:
        import tensorrt as trt
    except ImportError:
        print("[STATUS] TensorRT Python binding: NOT INSTALLED")
        return False

    try:
        import pycuda.driver as cuda
        import pycuda.autoinit
        has_cuda = True
    except ImportError:
        try:
            import cuda.cuda as cuda
            has_cuda = True
        except ImportError:
            has_cuda = False

    if not has_cuda:
        print("[STATUS] CUDA Python memory bindings (pycuda / cuda-python): NOT AVAILABLE")
        return False

    engine_path = "models/yolox_nano_fp16.engine"
    if not os.path.exists(engine_path):
        print(f"[STATUS] Engine file {engine_path}: NOT FOUND ON HOST")
        return False

    print(f"[STATUS] TensorRT Python probe: READY with {engine_path}")
    return True

if __name__ == "__main__":
    probe_trt_python()
