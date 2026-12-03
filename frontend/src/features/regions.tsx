import { useQuery } from '@tanstack/react-query'
import { poll } from '../services/polling'
import { Selector } from '@astryxdesign/core/Selector'
import { get } from '../services/api'

export interface RegionInfo {
  id: string
  name: string
  city: string
  country: string
  country_code: string
  group: string
  provider: string
  provider_region_id: string
  enabled: boolean
  worker_online: boolean
  available: boolean
  unavailable_reason: string | null
  recommended: boolean
  is_default: boolean
  last_error: string | null
}

export interface RegionCatalog { default_region: string | null; regions: RegionInfo[] }

/** Country hint from the browser's timezone (no geolocation prompt). India first otherwise. */
export function countryHint(): string {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone ?? ''
    const map: Record<string, string> = {
      'Asia/Kolkata': 'IN', 'Asia/Calcutta': 'IN', 'Asia/Singapore': 'SG', 'Asia/Tokyo': 'JP',
      'Asia/Hong_Kong': 'HK', 'Europe/Amsterdam': 'NL',
    }
    if (map[tz]) return map[tz]
    if (tz.startsWith('America/')) return 'US'
    if (tz.startsWith('Europe/')) return 'NL'
  } catch {
    /* fall through */
  }
  return 'IN'
}

export function flag(code: string): string {
  if (!/^[A-Z]{2}$/.test(code)) return ''
  return String.fromCodePoint(...[...code].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65))
}

export function regionLabel(r: Pick<RegionInfo, 'name' | 'city' | 'country' | 'country_code'>): string {
  const place = [r.city, r.country].filter(Boolean).join(', ')
  return `${flag(r.country_code) ? flag(r.country_code) + ' ' : ''}${r.name}${place ? ` — ${place}` : ''}`
}

export function useRegions() {
  return useQuery({
    queryKey: ['regions', countryHint()],
    queryFn: () => get<RegionCatalog>(`/api/regions?country=${countryHint()}`),
    refetchInterval: poll(30_000), // worker availability changes; keep the list honest
  })
}

/** Searchable, grouped region picker. Unavailable regions are shown disabled with the reason. */
export function RegionSelector({ value, onChange, catalog, isLoading, width = '100%' }: {
  value: string | null
  onChange: (id: string) => void
  catalog: RegionCatalog | undefined
  isLoading?: boolean
  width?: number | string
}) {
  const groups = new Map<string, RegionInfo[]>()
  for (const r of catalog?.regions ?? []) {
    if (!r.enabled) continue
    groups.set(r.group, [...(groups.get(r.group) ?? []), r])
  }
  const options = [...groups.entries()].map(([group, items]) => ({
    type: 'section' as const,
    label: group === 'India' ? `${flag('IN')} India` : group,
    options: items.map((r) => ({
      value: r.id,
      label: regionLabel(r),
      disabled: !r.available,
      description: [
        r.recommended && r.available ? 'Recommended' : null,
        r.available ? 'Worker online' : r.unavailable_reason,
        `${r.provider} · ${r.provider_region_id || r.id}`,
      ].filter(Boolean).join(' · '),
    })),
  }))
  const none = catalog && !catalog.regions.some((r) => r.available)
  return (
    <Selector
      label="Deployment region"
      description={none ? 'No region has a Rover worker online right now, so deploys cannot start.'
        : 'Choose where your service runs. It cannot be moved after creation.'}
      value={value ?? undefined}
      onChange={(v) => v && onChange(v)}
      options={options}
      hasSearch
      searchPlaceholder="Search country, city or region"
      emptySearchText="No region matches"
      isLoading={isLoading}
      width={width}
      status={none ? { type: 'warning', message: 'No deployable region' } : undefined}
    />
  )
}
