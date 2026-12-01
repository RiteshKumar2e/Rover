import { useState } from 'react'
import { FileUp, Plus, Trash2 } from 'lucide-react'
import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { HStack } from '@astryxdesign/core/HStack'
import { Icon } from '@astryxdesign/core/Icon'
import { IconButton } from '@astryxdesign/core/IconButton'
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl'
import { Switch } from '@astryxdesign/core/Switch'
import { Text } from '@astryxdesign/core/Text'
import { TextArea } from '@astryxdesign/core/TextArea'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { PasswordInput } from '../../components/PasswordInput'
import { looksSecret, parseDotenv, toDotenv } from './dotenv'

export interface EnvRow { key: string; value: string; is_secret: boolean }

const EMPTY: EnvRow = { key: '', value: '', is_secret: true }

/** Environment variables for a new service: aligned key/value rows, a bulk .env editor and file import. */
export function EnvEditor({ rows, onChange, errors }: {
  rows: EnvRow[]
  onChange: (rows: EnvRow[]) => void
  errors: Record<string, string>
}) {
  const [mode, setMode] = useState<'rows' | 'bulk'>('rows')
  const [bulk, setBulk] = useState('')
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null)

  const merge = (text: string, source: string) => {
    const parsed = parseDotenv(text)
    const byKey = new Map(rows.filter((r) => r.key).map((r) => [r.key, r]))
    for (const v of parsed.vars) {
      byKey.set(v.key, { key: v.key, value: v.value, is_secret: byKey.get(v.key)?.is_secret ?? looksSecret(v.key) })
    }
    const next = [...byKey.values()]
    onChange(next.length ? next : [EMPTY])
    setNotice(parsed.errors.length
      ? { ok: false, text: `${parsed.vars.length} variables from ${source}. Skipped: ${parsed.errors.join('; ')}` }
      : { ok: true, text: `${parsed.vars.length} variables from ${source}.` })
    return parsed
  }

  const importFile = (file: File | undefined) => {
    if (!file) return
    if (file.size > 256 * 1024) {
      setNotice({ ok: false, text: 'That file is larger than 256 KB; is it really a .env file?' })
      return
    }
    void file.text().then((t) => merge(t, file.name))
  }

  const set = (i: number, patch: Partial<EnvRow>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  const count = rows.filter((r) => r.key).length

  return (
    <VStack gap={3}>
      <HStack gap={2} hAlign="between" vAlign="center" wrap="wrap">
        <SegmentedControl label="Editor" value={mode} size="sm" onChange={(v) => {
          if (v === 'bulk') setBulk(toDotenv(rows))
          setMode(v as 'rows' | 'bulk')
        }}>
          <SegmentedControlItem value="rows" label="Key / value" />
          <SegmentedControlItem value="bulk" label="Bulk edit" />
        </SegmentedControl>
        <HStack gap={2} vAlign="center">
          <Text type="supporting">{count} {count === 1 ? 'variable' : 'variables'}</Text>
          <Button label="Import .env" size="sm" icon={<Icon icon={FileUp} />} clickAction={() => {
            const input = document.createElement('input')
            input.type = 'file'
            input.accept = '.env,text/plain'
            input.onchange = () => importFile(input.files?.[0])
            input.click()
          }} />
        </HStack>
      </HStack>
      {notice ? <Banner status={notice.ok ? 'success' : 'warning'} title={notice.text} onDismiss={() => setNotice(null)} /> : null}
      {mode === 'bulk' ? (
        <VStack gap={2}>
          <TextArea label="Variables" isLabelHidden rows={8} value={bulk} onChange={setBulk}
            placeholder={'DATABASE_URL=postgres://…\nNODE_ENV=production\n# comments are ignored'} />
          <HStack gap={2}>
            <Button label="Apply" variant="primary" size="sm" onClick={() => {
              const parsed = parseDotenv(bulk)
              const keep = rows.filter((r) => parsed.vars.some((v) => v.key === r.key))
              onChange(parsed.vars.length ? parsed.vars.map((v) => ({ ...v,
                is_secret: keep.find((r) => r.key === v.key)?.is_secret ?? looksSecret(v.key) })) : [EMPTY])
              setNotice(parsed.errors.length ? { ok: false, text: `Applied ${parsed.vars.length}. Skipped: ${parsed.errors.join('; ')}` }
                : { ok: true, text: `Applied ${parsed.vars.length} variables.` })
              setMode('rows')
            }} />
            <Button label="Cancel" size="sm" variant="ghost" onClick={() => setMode('rows')} />
          </HStack>
          <Text type="supporting">One KEY=value per line. Applying replaces the list above. Secret flags are kept for existing keys.</Text>
        </VStack>
      ) : (
        <VStack gap={2}>
          {rows.map((row, i) => (
            <HStack key={i} gap={2} vAlign="start" wrap="wrap">
              <TextInput label="Key" isLabelHidden={i > 0} value={row.key} width={240} placeholder="KEY"
                onChange={(v) => set(i, { key: v.trim(), is_secret: row.key || row.value ? row.is_secret : looksSecret(v) })}
                status={errors[`env.${i}`] ? { type: 'error', message: errors[`env.${i}`] } : undefined} />
              {row.is_secret ? (
                <PasswordInput label="Value" isLabelHidden={i > 0} value={row.value} width={300} autoComplete="off"
                  noun="value" onChange={(v) => set(i, { value: v })} />
              ) : (
                <TextInput label="Value" isLabelHidden={i > 0} value={row.value} width={300} autoComplete="off"
                  onChange={(v) => set(i, { value: v })} />
              )}
              <VStack paddingBlockStart={i > 0 ? 1 : 6}>
                <HStack gap={1} vAlign="center">
                  <Switch label="Secret" value={row.is_secret} onChange={(v) => set(i, { is_secret: v })} size="sm" />
                  <IconButton label={`Remove ${row.key || 'variable'}`} variant="ghost" icon={<Icon icon={Trash2} />}
                    onClick={() => onChange(rows.length > 1 ? rows.filter((_, j) => j !== i) : [EMPTY])} />
                </HStack>
              </VStack>
            </HStack>
          ))}
          <HStack><Button label="Add variable" size="sm" variant="ghost" icon={<Icon icon={Plus} />}
            onClick={() => onChange([...rows, { ...EMPTY }])} /></HStack>
          <Text type="supporting">Secret values are encrypted at rest and never shown again after saving. Rover sets PORT itself.</Text>
        </VStack>
      )}
    </VStack>
  )
}
