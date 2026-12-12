# m2a review: ALLOW (with low/medium notes)
Checked: sakk/stateless/muqabala/runner/base/trace/ibrah/mahw/play diffs, api/main.py route, lite.py, pass_at_k.
Repro (temp MIZAN_DATA_DIR): credential built at run time is covered in request and expected ("[redacted:api_key]"); in say_none/say_any it is refused. pass_at_k(5,0,1)=0, (5,5,5)=1, (3,1,5)=None, (5,4,2)=1.
Findings
1. Medium, backend/api/main.py imtihan_ibrah: ownership uses authorize_session(adopt_legacy=admin). Admin may adopt an ownerless legacy chat; spec says own chats only. Pre-existing helper semantics.
2. Low, ibrah.build: request (user message) is Satr-covered but not length-bounded; a 100 KB message becomes a stored task, re-run every Imtihan pass.
3. Low, ibrah._lines: an unreadable file reads as empty, so Mahw reports 0 removed and 0 traces while a copy may remain (receipt can look clean).
4. Low, amanah.scan_message only scans pasted regions; a bare injected sentence is not flagged, so say_any is not blocked for it (by Amanah design).
5. Note, sakk._evaluating: contextvar, reset in finally, no request field sets it, only runner.run_suite and muqabala.compare. A receipt written from a thread that loses context (run_in_executor) would escape; not found.
Not verified: frontend dialog/admin gating, color-ratchet, docs/api-reference entry, dynamic_tool_catalog (relied on builder's 177 pass).
