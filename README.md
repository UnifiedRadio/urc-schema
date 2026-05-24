# URC-v1 — Unified Radio Config Schema

Open schema specification for amateur radio channel configuration.  
License: **MIT** — any tool may implement this schema.

## Status

This package currently provides:

- the canonical URC-v1 JSON Schema
- example `.urc.yaml` documents
- a local validator script for manual verification

This repository does not currently publish `urc-schema` as an npm package.

## Project Role

`urc-schema` is the public, permissively licensed schema layer in the OpenRadio project family.

Related project docs:

- `../README.md`
- `../docs/project-topology.md`

## Overview

URC-v1 defines a vendor-neutral JSON/YAML format for radio channel profiles,
supporting both analog FM and DMR digital channels in a single unified document.

## Versioning And Compatibility

- `urc_version: "1.0"` is the current schema version used in this repo
- additive fields should be preferred over breaking shape changes
- if `schema/urc-v1.json` changes, update app-side mirrors at:
  - `../urm-app/src/types/urc.ts`
  - `../urm-app/crates/urm-core/src/schema/`

## Quick Start

```yaml
urc_version: "1.0"
profile:
  name: "My Channels"
  region: "JP"
  channels:
    - id: ch001
      name: "CALL-433"
      mode: analog_fm
      rx_freq_mhz: 433.000
      tx_freq_mhz: 433.000
      power: low
      bandwidth: narrow
      tags: []
      analog:
        tone_type: none
        scan: true
```

## Validate

```bash
npm install
npm run validate:example
```

Expected result: the example should print a successful validation message.

## Validation Dependencies

The validator script depends on:

- `ajv@8`
- `js-yaml@4`

These dependencies are declared in `package.json` for repeatable local validation.

## File Extensions

| Extension | Purpose |
|-----------|---------|
| `.urc.yaml` | Human-readable, version-control-friendly |
| `.urc.json` | Machine exchange, API payloads |
| `.urc.zip` | Bundle: profile + device templates + backups + logs |

## Schema

See [`schema/urc-v1.json`](schema/urc-v1.json) for the full JSON Schema definition.

## Device Catalog Sync

`data/devices.json` is the authoritative hardware catalog consumed by URM runtime.

- `scripts/sync-chirp-models.py` extracts mainstream CHIRP-backed models from CHIRP source.
- `data/devices.manual.json` carries manual additions and small overrides (for example non-CHIRP BLE models).
- The sync script merges both and rewrites `data/devices.json` in stable order.

Example:

```bash
python3 scripts/sync-chirp-models.py \
  --chirp-root /path/to/chirp \
  --manual data/devices.manual.json \
  --output data/devices.json
```

## Used By

- [OpenRadio](https://github.com/openradio/openradio) — Tauri desktop/mobile app
