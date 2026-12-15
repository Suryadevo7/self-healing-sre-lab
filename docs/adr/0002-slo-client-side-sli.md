# ADR-0002: Checkout SLO measured from the client side

- Status: accepted

## Context
The SLOs are 99.5% checkout availability and p95 < 400ms over 28 days. Server metrics (frontend
`http_server_requests_total`) miss failures the server never sees: ingress drops, DNS failures, and
connection resets where the frontend pod died.

## Decision
- The SLI comes from the **load generator** (`loadgen_requests_total{step="checkout",code}`), RUM-style.
  **Any non-2xx counts as an error**, `code="transport"` included. Because loadgen only sends well-formed
  journeys (it always adds an item first), a 4xx means the system lost the user's state. All label sets
  are pre-initialised so the ratio is never empty.
- History: the first version counted only `5xx|transport`. During GameDay, after a Redis failback, the
  cart kept writing to the demoted replica. Every add-to-cart failed, and every checkout returned
  `400 cart is empty`. The SLO showed 100% healthy through a total checkout outage. Excluding 4xx is
  right for anonymous user traffic, but wrong for a synthetic journey whose inputs you control.
- Latency SLI: share of checkouts under 0.4s (`le="0.4"` bucket) with a 95% objective, which is
  equivalent to "p95 < 400ms".
- Alerts are Sloth's multi-window, multi-burn-rate set (page 13.44x/5.6x, ticket 2.8x/0.933x). Fast
  cause alerts (1m windows) sit next to them and drive remediation. Burn alerts tell you *that* users
  hurt; cause alerts tell you *what to do*.
- Tickets are not routed to the remediator. A slow burn is not something to auto-fix.

## Consequences
- MTTD is measured against the cause alerts. A 28-day page alert needs minutes of sustained burn by
  design, which is the point of burn rates.
- The lab's SLI only sees what loadgen exercises. Production would use real-user telemetry.
