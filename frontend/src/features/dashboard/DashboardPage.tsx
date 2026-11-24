import { useQuery } from '@tanstack/react-query'

import { DemoBadge } from '@/components/DemoBadge'
import { KpiCard } from '@/components/KpiCard'
import { useMe } from '@/features/auth/auth'

import { AskPanel } from './AskPanel'
import { demoKpis } from './demoData'
import { EXPIRY_WINDOW_DAYS, fetchExpiries } from './expiriesApi'
import { PortfolioOverview } from './PortfolioOverview'
import { PropertyStatus } from './PropertyStatus'
import { RecentActivity } from './RecentActivity'
import { UpcomingExpiries } from '../documents/UpcomingExpiries'

function greeting() {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

export function DashboardPage() {
  const me = useMe()
  const expiries = useQuery({
    queryKey: ['expiries', EXPIRY_WINDOW_DAYS],
    queryFn: () => fetchExpiries(EXPIRY_WINDOW_DAYS),
    retry: false,
  })

  const firstName = me.data?.user.display_name.split(' ')[0] ?? ''

  // Only this card uses real data. The others are still computed from demo lists.
  const kpis = demoKpis.map((kpi) => {
    if (kpi.id !== 'kpi-expiries') return kpi
    return {
      ...kpi,
      value: expiries.data ? String(expiries.data.items.length) : '—',
      trend: expiries.isError
        ? 'Could not load'
        : expiries.data
          ? `Approved records, next ${EXPIRY_WINDOW_DAYS} days`
          : 'Loading...',
      trendKind: 'warning' as const,
      spark: [] as number[],
    }
  })

  return (
    <div className="space-y-6">
      <section className="pt-2">
        <h1 className="text-4xl font-semibold">
          {greeting()}
          {firstName ? `, ${firstName}` : ''}! 👋
        </h1>
        <p className="mt-2 text-lg text-muted-foreground">
          Here's what's happening with your properties today.
        </p>
        <div className="mt-4 h-1 w-24 rounded-full bg-linear-to-r from-[#A948F6] to-transparent" />
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <DemoBadge />
          <span className="text-xs text-muted-foreground">
            The Upcoming Expiries card and panel use approved records. Everything else here is still demo data.
          </span>
        </div>
      </section>

      <section aria-label="Key numbers" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((kpi) => (
          <KpiCard key={kpi.id} {...kpi} />
        ))}
      </section>

      <section
        aria-label="Portfolio, activity and assistant"
        className="grid gap-4 xl:grid-cols-[minmax(0,1.8fr)_minmax(0,1fr)_minmax(0,1fr)]"
      >
        <PortfolioOverview />
        <RecentActivity />
        <AskPanel />
      </section>

      <section aria-label="Property status and expiries" className="grid gap-4 lg:grid-cols-2">
        <PropertyStatus />
        <UpcomingExpiries />
      </section>
    </div>
  )
}