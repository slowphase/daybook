# Backup and disaster recovery

Generate an age identity with age-keygen on a trusted recovery device. Store the private identity away from the running application and backups. Export the single public recipient with age-keygen -y into auth/recipients. Generate an independent 32-byte binary MAC key with a secure random generator, for example with umask 077 and `openssl rand -out mac 32` in a private directory. Keep a secure independent copy. Install both recipients and mac under DAYBOOK_HOME/auth as 10001:10001, mode 0600. Never put recovery identities or service tokens into .env or the application. Verify independent access to the keys, administrator password at snapshot time, installation ID, source and image before relying on backup.

## Nightly job

Choose a local scheduler and timezone. A sample cron schedule is `0 2 * * *` in the host timezone. Schedule a single operator-controlled maintenance job with an exclusive host lock, a timeout covering all steps and a longer missed-run grace period. Use the following sequence.

1. Close ingress, stop and remove the serving container as described in INSTALL.md. Confirm no other writer. Run `docker compose run --rm -T backup scheduled-backup`. A manual interactive backup uses `docker compose run --rm backup backup`. Add `--login teachername` to the latter for an individual snapshot.
2. Require one new catalog/ID and archives/ID.age pair. The catalogue contains sensitive metadata. Keep it private. Check the archive SHA-256 against the catalogue and verify the authenticated pair in an isolated restore before relying on it. Escrow the installation ID independently. Never copy a live database.
3. Optionally encrypt the catalogue separately to the recovery recipient before transfer. Send only protected pairs, for example with rclone copyto or SFTP with a pinned host key. Download to a separate path and compare both SHA-256 values. Keep credentials outside the application. Use a separate recovery copy because ordinary synced storage can be changed or deleted.
4. Verify the installation, resume and check authenticated availability before signalling completion. On timeout stop the exact offline job and confirm exit before unlocking or resuming. Retain completed pairs on failure. Keep maintenance active on uncertainty. Alert on failure, missed completion and host loss using an independent notifier of your choice.
5. Choose retention to suit policy, for example seven daily and four weekly verified full sets plus protected snapshots. Review paired deletion separately. Preserve the last verified recovery point, upgrade snapshots and all pinned sets. The bundled scripts/backup_watch.py retention selector is a dry run. No hosted scheduler, automatic deletion or notification service is enabled by Compose.

## Restore offline

Practise in an isolated installation with matching image, environment, credentials and paths. Stage the selected encrypted archive and corresponding original catalogue in their separate directories. Use 0700 directories and 0600 files owned by the dedicated UID. Temporarily mount the recovery identity at /run/daybook-offline/identity on the host under the same restrictions. Close ingress and remove the serving container before any restore.

```sh
docker compose -f compose.yaml -f recovery.yaml run --rm backup cold --backup-id ID --login operator
docker compose run --rm operator verify
```

For complete loss use an empty state directory without init or bootstrap. Replace ID with the saved backup identifier. Confirm prod, then COLD followed by a space and the identifier, the independently stored installation ID and the administrator password at backup time. For an existing installation substitute `restore --backup-id ID` for the cold command and arguments, then confirm FULL. For an individual backup add --login with its exact target account and supply the current owner password privately.

After interruption preserve all files. Inspect the maintenance journal with the matching release and use the offline backup service's recover command for a pending journal. Stop if validation fails. Recheck integrity, ownership, sessions, roles, disabled users and passwords against changes since the snapshot. Remove the temporary identity mount and secure the host copy. Verify historical records and account isolation privately before resuming. Record the rehearsal and repeat after key or release changes.
