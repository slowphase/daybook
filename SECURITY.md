# Security

Use a dedicated UID, private local storage, strict TLS, a single serving worker, least privilege and an authenticated network boundary. Keep databases and backup credentials separate. Limit host and proxy logs to operational metadata. Do not enable request, header or body capture. Disable caching at intermediaries. Never trust forwarded identity without separate validation. Keep the operating system and Docker patched. Review image advisories before use, especially for a different exposure model. Do not expose the backend directly.

Report vulnerabilities privately to the repository maintainer using private vulnerability reporting when available. Do not publish credentials, personal information, teaching records or exploit details in issues.
