import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RegionSelector, countryHint, flag, regionLabel, type RegionCatalog, type RegionInfo } from '../features/regions'

const base = { provider: 'azure', enabled: true, worker_online: false, available: false, recommended: false,
  is_default: false, last_error: null, unavailable_reason: 'No Rover worker online in this region' }
const r = (o: Partial<RegionInfo>): RegionInfo => ({ ...base, id: 'x', name: 'X', city: '', country: '', country_code: '',
  group: 'Other', provider_region_id: 'x', ...o } as RegionInfo)

const CATALOG: RegionCatalog = {
  default_region: 'westindia',
  regions: [
    r({ id: 'centralindia', name: 'Central India', city: 'Pune', country: 'India', country_code: 'IN', group: 'India', recommended: true, provider_region_id: 'centralindia' }),
    r({ id: 'westindia', name: 'West India', city: 'Mumbai', country: 'India', country_code: 'IN', group: 'India', worker_online: true, available: true, unavailable_reason: null, provider_region_id: 'westindia' }),
    r({ id: 'southeastasia', name: 'Southeast Asia', city: 'Singapore', country: 'Singapore', country_code: 'SG', group: 'Asia Pacific', provider_region_id: 'southeastasia' }),
    r({ id: 'off', name: 'Disabled one', enabled: false }),
  ],
}

describe('region helpers', () => {
  it('builds flags and searchable labels', () => {
    expect(flag('IN')).toBe('🇮🇳')
    expect(flag('')).toBe('')
    expect(regionLabel(CATALOG.regions[0])).toBe('🇮🇳 Central India — Pune, India')
  })

  it('derives an India-first country hint from the timezone', () => {
    const spy = vi.spyOn(Intl.DateTimeFormat.prototype, 'resolvedOptions')
    spy.mockReturnValue({ timeZone: 'Asia/Kolkata' } as Intl.ResolvedDateTimeFormatOptions)
    expect(countryHint()).toBe('IN')
    spy.mockReturnValue({ timeZone: 'Asia/Singapore' } as Intl.ResolvedDateTimeFormatOptions)
    expect(countryHint()).toBe('SG')
    spy.mockReturnValue({ timeZone: 'Antarctica/Troll' } as Intl.ResolvedDateTimeFormatOptions)
    expect(countryHint()).toBe('IN')
  })
})

describe('RegionSelector', () => {
  it('groups India first, disables regions without a worker and explains why', async () => {
    const onChange = vi.fn()
    render(<RegionSelector value="westindia" onChange={onChange} catalog={CATALOG} />)
    await userEvent.click(screen.getByRole('button', { name: /Deployment region/ }))
    const pune = await screen.findByRole('option', { name: /Central India — Pune, India/ })
    expect(pune).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getAllByText(/No Rover worker online in this region/).length).toBeGreaterThan(0)
    expect(screen.queryByRole('option', { name: /Disabled one/ })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('option', { name: /West India — Mumbai, India/ }))
    expect(onChange).toHaveBeenCalledWith('westindia')
  })

  it('warns when no region can take a deploy', () => {
    render(<RegionSelector value={null} onChange={() => {}} catalog={{ default_region: null, regions: CATALOG.regions.map((x) => ({ ...x, available: false })) }} />)
    expect(screen.getByText(/No region has a Rover worker online/)).toBeInTheDocument()
  })
})
