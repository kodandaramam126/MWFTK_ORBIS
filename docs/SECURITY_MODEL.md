# Security

| Rule | How |
|---|---|
| A device proves its role | Mission Link: a token bound to one role, checked by the server. The Ground Station needs the operator token, the Simulator a 5-minute code |
| Decisions need the operator | Approving a simulated burn, agent actions and recording a review check the operator token on the server |
| Guessing is slow | 5 wrong operator tokens from one address: 60 s pause |
| No default token | If none is set, the server makes a one-time token at start |
| Only the local network | Other addresses are refused. This is an extra layer, not a login |
| Keys stay on the server | They are never sent to a browser or written to the log |
| Old decisions are refused | Generation, revision and state checks; response studies about real data expire after an hour |
| Uploaded messages are untrusted | Size limit; XML entities and DOCTYPE refused |

## Known gaps

- `ORBIS_LINK_REQUIRED=false` trusts the role in the address. Use it for tests only.
- Traffic is not encrypted (HTTP). On shared Wi-Fi, choose a long operator token.
- Reading, running predictions and running response studies need no token inside the local network.
- The log is not tamper-proof.
