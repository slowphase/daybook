# Install on Linux amd64

Use a dedicated directory, Docker Engine with Compose v2, a local filesystem with reliable file locks, and an HTTPS reverse proxy. Run commands in the extracted directory under an authorised Docker administrator. Check available memory, storage and any existing services first. Check UID/GID 10001 are unused by other services and reserve them for this installation. Choose a different dedicated pair throughout Compose and the filesystem if needed. Never share state between installations.

1. Check the published SHA-256. Review .env.example. Set PUBLIC_ORIGIN to the exact external HTTPS origin without a trailing slash. These examples use planner.example.org. Keep DAYBOOK_HOME at /var/lib/daybook or adjust every path. Use a fresh path with no symlinks. Do not place secrets or data in the source tree.
2. From the clean extracted source root, give the non-root image user read access to the public build inputs. Some ZIP tools or restrictive shell masks extract them owner-only. Run these commands before adding any local files. Never apply these permissions to .env, certificates, credentials or storage.

```sh
find api migrations docs public web scripts -type d -exec chmod 755 {} +
find api migrations docs public web scripts -type f -exec chmod 644 {} +
chmod 644 THIRD_PARTY_LICENSES.md index.html package.json package-lock.json requirements.lock tsconfig.json
```

3. Copy .env.example to .env and set the values above. Prepare directories. The example assumes the reverse proxy worker group is www-data. Give only the proxy group traversal to the socket directory. All other subdirectories are private. Substitute the appropriate local group.

```sh
sudo install -d -m 0711 -o root -g root /var/lib/daybook
sudo install -d -m 0700 -o 10001 -g 10001 /var/lib/daybook/{state,archives,catalog,auth,tls}
sudo install -d -m 0710 -o 10001 -g www-data /var/lib/daybook/socket
docker compose config --quiet
docker build --platform linux/amd64 -t daybook:1.0.0 .
docker compose run --rm operator init
docker compose run --rm operator bootstrap --login operator
docker compose run --rm operator verify
```

Use Bash for brace expansion. Build requires network access to the pinned upstream inputs. Run init and bootstrap once only. At the terminal type prod and enter a unique 14–128 character password privately. Store it in a password manager. Save the image ID and keep the matched source and image privately for recovery.

4. Put the origin certificate chain and key in tls/origin.pem and tls/origin.key, readable by 10001 only. The certificate SAN must match the configured host. Configure the host proxy with its own browser-trusted certificate. For example, inside an existing dedicated nginx HTTPS server block with an exact server_name, upstream trust bundle and unknown hosts rejected at the default server, use

```nginx
location / {
    proxy_pass https://unix:/var/lib/daybook/socket/application.sock:;
    proxy_ssl_server_name on;
    proxy_ssl_name planner.example.org;
    proxy_ssl_verify on;
    proxy_ssl_trusted_certificate /etc/nginx/daybook-ca.pem;
    proxy_set_header Host planner.example.org;
    proxy_cache off;
    access_log off;
}
```

Validate configuration and check listener availability, Docker mappings and reservations before enabling a listener. Keep restrictive log settings at every hop. Do not expose the socket or publish application ports. The application uses TLS even over the Unix socket. Use a trusted private network or an authenticated perimeter. An optional identity proxy must enforce its own policy. Daybook always requires separate sign-in.

5. Configure backups before entering data. Run `docker compose up -d app`. Check `docker compose ps`, verify TLS and sign in through the configured origin. Use Settings → Accounts to add a teacher. Sign out, sign in as that teacher, set the local timezone, academic dates, cycle anchor and bell times, then configure classes. Start with fictional records and rehearse restoration. Verify a controlled restart before relying on automatic recovery.

## Maintenance

Enable Docker at boot according to host policy. The application uses unless-stopped. For maintenance close ingress and remove only the serving container with `docker compose stop app && docker compose rm -f app`. Confirm no other writer or offline job is running. Keep ingress closed across interruptions. Run `docker compose run --rm operator verify` before resuming with `docker compose up -d app`. Verify sign-in and the correct workspace before reopening. If startup fails, check ownership, maintenance status, socket permissions, certificate names and disk space. Never delete maintenance markers or disable TLS.

For upgrades retain a verified pre-upgrade pair and matching release. Rehearse on a separate copy first. Stop as above, build the new tagged image, run `docker compose run --rm backup upgrade` with the new configuration if the target release requires migration, verify and resume. For rollback use the prior release with its matching snapshot in a separate empty installation. Never downgrade a live database in place.
