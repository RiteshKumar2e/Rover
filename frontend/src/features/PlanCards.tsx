import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { QueryState } from '../components/QueryState'
import { get } from '../services/api'
import { quotaValue } from '../services/format'
import type { Plan } from '../types/api'

function entitlementText(e: Plan['entitlements'][number]): string {
  if (e.key === 'sleep_after_idle_minutes') return e.value > 0 ? `After ${e.value} min idle` : 'Never'
  return `${quotaValue(e.value, e.unit)}${e.key === 'instance_hours' && e.value > 0 ? ' / month, shared' : ''}`
}

function price(plan: Plan): { amount: string; note: string } {
  if (plan.price_cents_monthly === 0) return plan.is_available ? { amount: 'Free', note: 'No card required' } : { amount: '—', note: 'Pricing not set' }
  return { amount: `$${(plan.price_cents_monthly / 100).toFixed(0)}`, note: 'per month' }
}

/** Plans and limits come from the server's plan/entitlement tables; nothing is hardcoded here. */
export function PlanCards() {
  const plans = useQuery({ queryKey: ['plans'], queryFn: () => get<Plan[]>('/api/plans') })
  return (
    <QueryState query={plans} rows={2}>
      {(data) => data.length === 0 ? (
        <p className="muted">No plans are configured on this installation yet.</p>
      ) : (
        <div className="plans" style={{ ['--plans' as string]: Math.min(data.length, 3) }}>
          {data.map((plan) => {
            const p = price(plan)
            return (
              <section key={plan.id} className={`plan${plan.is_available ? '' : ' plan--proposed'}`} aria-labelledby={`plan-${plan.id}`}>
                <header className="plan__head">
                  <h3 id={`plan-${plan.id}`}>{plan.name}</h3>
                  <span className={`tag ${plan.is_available ? 'tag--available' : 'tag--planned'}`}>
                    {plan.is_available ? 'Available' : 'Proposed'}
                  </span>
                </header>
                <p className="plan__desc">{plan.description}</p>
                <p className="plan__price"><span>{p.amount}</span> <small>{p.note}</small></p>
                <dl className="plan__list">
                  {plan.entitlements.map((e) => (
                    <div key={e.key}>
                      <dt>{e.label}</dt>
                      <dd>{entitlementText(e)}</dd>
                    </div>
                  ))}
                </dl>
                {plan.is_available
                  ? <Link className="btn btn--primary btn--block" to="/register">Start deploying</Link>
                  : <>
                      <button type="button" className="btn btn--secondary btn--block" disabled>Coming soon</button>
                      <p className="plan__desc">In development, pricing not final. Start on Free today.</p>
                    </>}
              </section>
            )
          })}
        </div>
      )}
    </QueryState>
  )
}
