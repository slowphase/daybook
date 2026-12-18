# Distribution inventory

Use the Dockerfile digest pins, requirements.lock with hashes, package-lock.json with integrity entries, and scripts/runtime.json, go.mod and go.sum under scripts for the Linux build. The runtime builds age and age-keygen from pinned inputs. See THIRD_PARTY_LICENSES.md for declared terms and docs/notices for upstream texts. Development and browser tooling is installed separately.

This source package ships no installed packages, browser, operating system, compiled age tool or prebuilt image. Preserve original third-party authorship and notices. Distribute the complete generated notices.txt with web assets. Binary redistribution requires separate review of bundled components, platform licences, corresponding source obligations and an image-specific SBOM and scan. Local builds are not guaranteed byte-identical to each other.
