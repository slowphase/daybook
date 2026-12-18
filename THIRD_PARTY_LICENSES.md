# Daybook 1.0.0 third-party inventory
Snapshot of the locked Python and npm dependency graphs. Python rows reflect the installed wheels. npm includes optional platform variants even where not installed here.

[Lucide ISC and Feather MIT](docs/evidence/lucide-react-1.91.0-LICENSE.txt) must travel together. [age and age-keygen 1.4.0](docs/notices/age.txt) use BSD-3-Clause. [Python notices](docs/notices/python.txt) and [installed npm notices](docs/notices/npm.txt) are bundled. See DEPENDENCIES.md for image and release gates. Pinned Node 24.24.0 includes npm 11.21.3, Python 3.13.18 uses pip 26.2.2 in this development environment. Playwright-managed Chromium, Firefox and WebKit are external testing tools only. No browser binary is redistributed here.

## Python
|Package|Version|Declared terms|Use|
|---|---|---|---|
|XlsxWriter|3.3.6|BSD-2-Clause|runtime typed exports|
|openpyxl|3.1.5|MIT|test reader|
|et-xmlfile|2.0.0|MIT and bundled Python terms|test reader dependency|
|alembic|1.20.1|MIT|runtime|
|annotated-doc|0.0.7|MIT|runtime|
|annotated-types|0.8.0|MIT|runtime|
|anyio|4.16.0|MIT|runtime|
|argon2-cffi|25.1.0|MIT|runtime|
|argon2-cffi-bindings|26.2.0|MIT|runtime|
|certifi|2026.11.20|MPL-2.0|tests|
|cffi|2.1.1|MIT-0|runtime|
|click|8.5.1|BSD-3-Clause|runtime|
|fastapi|0.168.0|MIT|runtime|
|h11|0.16.0|MIT|runtime|
|httpcore|1.0.9|BSD-3-Clause|tests|
|httpx|0.29.0|BSD-3-Clause|tests|
|idna|3.22|BSD-3-Clause|runtime|
|iniconfig|2.3.1|MIT|tests|
|Mako|1.4.3|MIT|runtime|
|MarkupSafe|3.0.4|BSD-3-Clause|runtime|
|opentelemetry-api|1.46.1|Apache-2.0|runtime|
|packaging|26.4|Apache-2.0 OR BSD-2-Clause|tests|
|pluggy|1.7.0|MIT|tests|
|pycparser|3.12|BSD-3-Clause|runtime|
|pydantic|2.14.4|MIT|runtime|
|pydantic_core|2.50.5|MIT|runtime|
|Pygments|2.21.0|BSD-2-Clause|tests|
|pytest|9.2.0|MIT|tests|
|SQLAlchemy|2.1.10|MIT|runtime|
|starlette|1.10.0|BSD-3-Clause|runtime|
|typing-inspection|0.4.5|MIT|runtime|
|typing_extensions|4.16.0|PSF-2.0|runtime|
|uvicorn|0.56.0|BSD-3-Clause|runtime|

## npm
|Package|Version|Registry terms|Scope|Local notice|
|---|---|---|---|---|
|@axe-core/playwright|4.14.1|MPL-2.0|build/test|included|
|@jridgewell/resolve-uri|3.1.3|MIT|build/test|included|
|@jridgewell/sourcemap-codec|1.6.0|MIT|build/test|included|
|@jridgewell/trace-mapping|0.3.31|MIT|build/test|included|
|@oxc-project/types|0.161.0|MIT|build/test|included|
|@playwright/test|1.66.0|Apache-2.0|build/test|included|
|@rolldown/binding-android-arm-eabi|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-android-arm64|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-darwin-arm64|1.4.0|MIT|build/test|review separately|
|@rolldown/binding-darwin-x64|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-freebsd-x64|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-linux-arm-gnueabihf|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-linux-arm64-gnu|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-linux-arm64-musl|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-linux-ppc64-gnu|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-linux-s390x-gnu|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-linux-x64-gnu|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-linux-x64-musl|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-openharmony-arm64|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-wasm32-wasi|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-win32-arm64-msvc|1.4.0|MIT|build/test|other platform|
|@rolldown/binding-win32-x64-msvc|1.4.0|MIT|build/test|other platform|
|@rolldown/pluginutils|1.1.2|MIT|build/test|included|
|@types/chai|5.2.3|MIT|build/test|included|
|@types/deep-eql|4.0.2|MIT|build/test|included|
|@types/estree|1.0.11|MIT|build/test|included|
|@types/react|19.3.3|MIT|client|included|
|@types/react-dom|19.3.0|MIT|build/test|included|
|@typescript/typescript-aix-ppc64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-darwin-arm64|7.0.2|Apache-2.0|build/test|included|
|@typescript/typescript-darwin-x64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-freebsd-arm64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-freebsd-x64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-linux-arm|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-linux-arm64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-linux-loong64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-linux-mips64el|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-linux-ppc64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-linux-riscv64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-linux-s390x|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-linux-x64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-netbsd-arm64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-netbsd-x64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-openbsd-arm64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-openbsd-x64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-sunos-x64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-win32-arm64|7.0.2|Apache-2.0|build/test|other platform|
|@typescript/typescript-win32-x64|7.0.2|Apache-2.0|build/test|other platform|
|@vitest/mocker|5.1.2|MIT|build/test|included|
|@vitest/spy|5.1.2|MIT|build/test|included|
|assertion-error|2.0.1|MIT|build/test|included|
|axe-core|4.14.1|MPL-2.0|build/test|included|
|chai|6.3.0|MIT|build/test|included|
|csstype|3.2.4|MIT|client|included|
|detect-libc|2.1.2|Apache-2.0|build/test|included|
|es-module-lexer|2.3.2|MIT|build/test|included|
|estree-walker|3.0.3|MIT|build/test|included|
|expect-type|1.4.0|Apache-2.0|build/test|included|
|fdir|6.5.0|MIT|build/test|included|
|fsevents|2.3.3|MIT|build/test|included|
|lightningcss|1.33.0|MPL-2.0|build/test|included|
|lightningcss-android-arm64|1.33.0|MPL-2.0|build/test|other platform|
|lightningcss-darwin-arm64|1.33.0|MPL-2.0|build/test|included|
|lightningcss-darwin-x64|1.33.0|MPL-2.0|build/test|other platform|
|lightningcss-freebsd-x64|1.33.0|MPL-2.0|build/test|other platform|
|lightningcss-linux-arm-gnueabihf|1.33.0|MPL-2.0|build/test|other platform|
|lightningcss-linux-arm64-gnu|1.33.0|MPL-2.0|build/test|other platform|
|lightningcss-linux-arm64-musl|1.33.0|MPL-2.0|build/test|other platform|
|lightningcss-linux-x64-gnu|1.33.0|MPL-2.0|build/test|other platform|
|lightningcss-linux-x64-musl|1.33.0|MPL-2.0|build/test|other platform|
|lightningcss-win32-arm64-msvc|1.33.0|MPL-2.0|build/test|other platform|
|lightningcss-win32-x64-msvc|1.33.0|MPL-2.0|build/test|other platform|
|lucide-react|1.91.0|ISC|client|included|
|magic-string|1.4.5|MIT|build/test|included|
|nanoid|3.3.20|MIT|build/test|included|
|napi-windows-process-start-time|0.1.0|MIT|build/test|other platform|
|obug|3.0.0|MIT|build/test|included|
|picocolors|1.1.1|ISC|build/test|included|
|picomatch|4.0.7|MIT|build/test|included|
|playwright|1.66.0|Apache-2.0|build/test|included|
|playwright-core|1.66.0|Apache-2.0|build/test|included|
|postcss|8.5.35|MIT|build/test|included|
|react|19.3.1|MIT|client|included|
|react-dom|19.3.1|MIT|client|included|
|rolldown|1.4.0|MIT|build/test|included|
|scheduler|0.28.0|MIT|client|included|
|source-map-js|1.3.0|BSD-3-Clause|build/test|included|
|std-env|4.3.0|MIT|build/test|review separately|
|tinybench|6.2.5|MIT|build/test|included|
|tinyexec|1.5.1|MIT|build/test|included|
|tinyglobby|0.2.17|MIT|build/test|included|
|typescript|7.0.2|Apache-2.0|build/test|included|
|vite|8.4.2|MIT|build/test|included|
|vitest|5.1.2|MIT|build/test|included|
|why-is-node-running|3.2.1|MIT|build/test|included|

## Web assets

The build bundles complete Lucide ISC, Feather MIT, React, ReactDOM and Scheduler notices at /notices.txt. Keep this file with every web distribution. See DEPENDENCIES.md for the boundary of the source package.
