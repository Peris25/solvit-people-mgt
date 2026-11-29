# Password recovery and email actions

29 November 2026

The recovery page keeps a visible Resend reset link button after the first request. It preserves the address, allows an initial request and two resends, and shows a countdown using the server Retry-After response when throttled. Changing the address does not bypass the visible wait.

The persistent cross-worker limiter permits three requests per normalized email per fixed 15-minute window, including nonexistent accounts. The shared-IP allowance is 100 per window, raised from 10 so an office connection can support staff requesting recovery simultaneously. Both limits remain bounded. A throttled request returns 429 and a Retry-After value rather than a misleading confirmation. Known and unknown addresses use the same rules and response. Retry-After is exposed through the existing allowed-origin CORS policy.

Each newly issued token replaces the prior one; tokens expire 15 minutes after the request and are single-use. Password history, MFA state, account eligibility, credential hashing and session invalidation remain enforced. Rate limits are unchanged by page reload or server worker changes. Email contents explain the reset action, expiry, most recent request rule, resend allowance and IT support route. Raw reset credentials remain excluded from logs and retry queues.

Shared button rendering covers newly generated workflow emails and existing stored templates as they are sent. HTTPS destinations and visible labels are preserved. Email/contact links are retained as contact links. HTML uses inline button styling; plain-text alternatives retain the same destination. Existing branded/empty-message validation and deduplication still run. Leave notices identify the authorized employee and request dates/status, without sending reasons, diagnoses or attachments.

Verification uses synthetic accounts, mocked email delivery, limiter boundaries, repeated requests, HTTP/CORS headers, token replacement, email rendering and the portal resend UI. No actual staff reset or workflow email is sent by these checks.
