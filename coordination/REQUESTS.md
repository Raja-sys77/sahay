# Cross-Agent Requests Queue (`coordination/REQUESTS.md`)

This file is the single queue for cross-agent requests.
**Only the Board Operator may execute commands on the board.**
Workers append requests here. The Board Operator processes them in FIFO order, writes outputs to `coordination/board_out/<req_id>.txt`, and marks them `DONE`.

---

