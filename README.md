![daybook. — Your teaching day, organised.](docs/assets/daybook-hero.webp)

<p align="center">
  <a href="https://github.com/slowphase/daybook/releases/latest"><img alt="Release v1.0.0" src="docs/assets/release.svg"></a>
  <a href="LICENSE"><img alt="MIT licence" src="docs/assets/licence.svg"></a>
  <a href="INSTALL.md"><img alt="Docker Compose" src="docs/assets/docker.svg"></a>
  <a href="#your-server-your-data"><img alt="Self-hosted" src="docs/assets/hosting.svg"></a>
</p>

**Daybook is a free, open-source, self-hosted teacher planner.** Open your day to see what you’re teaching, where you’re going and what you planned. From a lesson, jump straight to the class, its markbook or the seating plan for that room.

[Download the latest release](https://github.com/slowphase/daybook/releases/latest) · [Install Daybook](INSTALL.md) · [Back up and restore](BACKUP.md)

## Features

<p>
  <picture><img src="docs/assets/features/planner.svg" alt="" width="32" height="88" align="left"></picture>
  <strong>Lesson planner</strong><br>
  Daily and weekly views, dated lesson notes, recurring lessons, weekly tasks and scratchpad.
</p>

---

<p>
  <picture><img src="docs/assets/features/timetable.svg" alt="" width="32" height="88" align="left"></picture>
  <strong>Timetable</strong><br>
  Configurable teaching cycles, bell times, academic calendars, class colours and lesson rescheduling.
</p>

---

<p>
  <picture><img src="docs/assets/features/markbook.svg" alt="" width="32" height="88" align="left"></picture>
  <strong>Markbook</strong><br>
  Grouped assessment columns, numerical and symbolic results, reporting snapshots and CSV/XLSX exports.
</p>

---

<p>
  <picture><img src="docs/assets/features/seating.svg" alt="" width="32" height="88" align="left"></picture>
  <strong>Seating plans</strong><br>
  Custom room layouts, drag-and-drop student placement, locked seats, randomisation and printable plans.
</p>

---

<p>
  <picture><img src="docs/assets/features/classes.svg" alt="" width="32" height="88" align="left"></picture>
  <strong>Class management</strong><br>
  Student rosters, enrolment changes and linked teaching records.
</p>

---

<p>
  <picture><img src="docs/assets/features/rollover.svg" alt="" width="32" height="88" align="left"></picture>
  <strong>Academic year rollover</strong><br>
  Start a fresh academic year, selectively reuse existing structures and retain historical records.
</p>

---

<p>
  <picture><img src="docs/assets/features/personalisation.svg" alt="" width="32" height="88" align="left"></picture>
  <strong>Personalisation</strong><br>
  Six colour schemes, light and dark modes, independent class colours and tablet-friendly layouts.
</p>

---

<p>
  <picture><img src="docs/assets/features/hosting.svg" alt="" width="32" height="88" align="left"></picture>
  <strong>Self-hosted by design</strong><br>
  Separate teaching workspaces, account management, encrypted backups and recovery.
</p>

<br clear="left">

## Screenshots

All examples use fictional teaching data. Select any screenshot to open it at full resolution.

**Planner · Graphite Teal dark** — Open today’s lessons alongside your weekly tasks and scratchpad. Unfinished tasks roll forward, and the same panel is available in Timetable.

[![Monday’s lesson notes, weekly tasks and scratchpad in the default Graphite Teal theme](docs/assets/planner.png)](docs/assets/planner.png)

**Timetable · Week A** — Set a one-week, A/B or longer cycle with different bell times for short days. Reschedule a single lesson without changing the weekly pattern or losing its notes.

[![Five teaching days with colour-coded classes, rooms, breaks and a shorter Wednesday](docs/assets/timetable.png)](docs/assets/timetable.png)

**Markbook · 8A Science** — Keep a practical’s score, grade and feedback together. A snapshot preserves the calculation and any grade override even if marks change later.

[![Field study assessment with grouped score, criterion, percentage, grade and comment columns](docs/assets/markbook.png)](docs/assets/markbook.png)

**Seating plans · Teaching view** — Reuse a room layout across classes and switch between saved plans. Each class and room has its own active plan.

[![Twenty fictional students seated in Lab 1 in view-only teaching mode](docs/assets/seating.png)](docs/assets/seating.png)

**Planner · Lagoon light** — Choose a light or dark appearance, or follow your system setting. Class colours stay independent of the theme.

[![The same Monday lesson notes and weekly panel in Lagoon light mode](docs/assets/light.png)](docs/assets/light.png)

**Week view · Compact tablet viewport** — Compare dated lesson notes across the week. This image shows a browser viewport. Physical iPad, Home Screen, Apple Pencil and classroom workflow checks are deferred to January 2027.

<p align="center">
  <a href="docs/assets/tablet-week.png"><img src="docs/assets/tablet-week.png" width="440" alt="Monday and Tuesday lesson cards side by side in a portrait tablet-sized browser"></a>
</p>

## Your server, your data

Daybook runs on your own server. The React and TypeScript interface talks to a FastAPI backend. A central SQLite database manages accounts, and each teacher has a separate SQLite teaching database. SQLAlchemy and Alembic handle database access and migrations.

You control storage, access and recovery. Daybook supports encrypted backups, individual workspace restoration and complete installation recovery. You choose the schedule, retention, off-site destination and monitoring service. Keep recovery credentials separate from backups and practise restoring before relying on them.

No paid subscription or particular cloud provider is required. Daybook needs a connection to your server for editing. Only static application assets are cached for the web app.

## Getting started

1. **Prepare a host.** Use Linux amd64, Docker Engine with Compose, a local filesystem with reliable locking and an HTTPS reverse proxy. You’ll need Docker administration privileges, a dedicated filesystem identity, TLS certificates and network access to fetch the pinned build inputs.
2. **[Follow the installation guide](INSTALL.md).** Verify the release checksum, configure the public origin and private directories, build the image, initialise the installation and create the first administrator in a terminal.
3. **[Set up recovery](BACKUP.md).** Prepare the age encryption keys and separate authentication key, schedule backups and test an isolated restore. Review the [security guidance](SECURITY.md) before adding records.
4. **Set up your teaching workspace.** Create a teacher account in Settings, sign in and enter your terms, cycle anchor and bell times. Try one class with fictional students first.

Preview a CSV roster before importing it. When students join, leave or return, their earlier marks and enrolments stay on record. At year end, preview what to reuse, such as bell schedules and assessment templates. Marks, lesson notes, reporting results and seating assignments stay in their original year.

For ongoing operation, see [maintenance, upgrades and rollback](INSTALL.md#maintenance), [recovery procedures](BACKUP.md) and the [release notes](RELEASE.md).

**Spreadsheet compatibility.** Daybook distinguishes zero from a blank, absence, exemption or not-applicable result. Native Excel checks cover the en-AU locale. Other locales remain unverified. Import CSV identifiers as text to preserve leading zeroes. Daybook refuses XLSX exports that would lose required numeric precision.

To help with Daybook, read the [contribution guide](CONTRIBUTING.md). Please use fictional examples in reports and follow the [private reporting guidance](SECURITY.md) for security issues.

## Licence

Daybook is released under the [MIT licence](LICENSE). See [third-party licences and attributions](THIRD_PARTY_LICENSES.md) for the libraries, icons and tools it uses. The feature icons use [Lucide artwork under the ISC and Feather MIT licences](docs/evidence/lucide-react-1.91.0-LICENSE.txt).
