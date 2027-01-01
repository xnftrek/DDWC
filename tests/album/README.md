# Album tests

`test_album.py` tests the gatekeeper (`album/worker.js`) and the album page against `wrangler dev` on port 8787, started with
`--var RPC:http://127.0.0.1:8790` and a local R2 bucket `ddwc-album` holding `01.m4a` to `11.m4a`. The network is faked: nothing
reaches mainnet and nothing is sent. `rehearse.py` runs the purchase for the game wallet against real mainnet without signing or
sending. Both expect the full tracks and the page under `/Users/cptspike/DDWC/album/`; the full tracks are never in this repository.
