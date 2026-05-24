#!/usr/bin/env node
// URC-v1 schema validator
// Usage: node validate.js <file.urc.yaml|file.urc.json>

const fs = require('fs')
const path = require('path')

async function main() {
  const Ajv = (await import('ajv/dist/2020.js')).default
  const yaml = await import('js-yaml')

  const file = process.argv[2]
  if (!file) {
    console.error('Usage: node validate.js <file.urc.yaml|file.urc.json>')
    process.exit(1)
  }

  const schemaPath = path.join(__dirname, '../schema/urc-v1.json')
  const schema = JSON.parse(fs.readFileSync(schemaPath, 'utf8'))
  const raw = fs.readFileSync(file, 'utf8')
  const data = file.endsWith('.yaml') || file.endsWith('.yml')
    ? yaml.load(raw)
    : JSON.parse(raw)

  const ajv = new Ajv({ strict: false })
  const validate = ajv.compile(schema)
  const valid = validate(data)

  if (valid) {
    const ch = data.profile?.channels?.length ?? 0
    console.log(`✓ Valid URC-v1 — ${ch} channel(s)`)
  } else {
    console.error('✗ Validation errors:')
    for (const err of validate.errors ?? []) {
      console.error(`  ${err.instancePath || '/'}: ${err.message}`)
    }
    process.exit(1)
  }
}

main().catch(e => { console.error(e); process.exit(1) })
