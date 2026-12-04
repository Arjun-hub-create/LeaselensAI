import { useQuery } from '@tanstack/react-query'
import { Building2, ChevronLeft } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'

import { DemoBadge } from '@/components/DemoBadge'
import { GlassCard } from '@/components/GlassCard'
import { EmptyState, ErrorState, Skeleton } from '@/components/states'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { useMe } from '@/features/auth/auth'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'

import { propertyTypeLabels } from './demoProperties'
import { fetchProperty } from './propertiesApi'
import type { PropertyDetail } from './propertiesApi'
import { PropertyDocuments } from './PropertyDocuments'
import { PropertyFacts } from './PropertyFacts'
import { BalanceCards, PropertyLedger } from './PropertyLedger'

const TABS = [
  { key: 'overview', label: 'Overview' },
  { key: 'documents', label: 'Documents' },
  { key: 'facts', label: 'Approved facts' },
  { key: 'ledger', label: 'Ledger' },
] as const

function Overview({ property }: { property: PropertyDetail }) {
  const address = [property.address.line1, property.address.line2, property.address.postal_code]
    .filter(Boolean)
    .join(', ')
  const rows: [string, string][] = [
    ['Code', property.property_code],
    ['Type', propertyTypeLabels[property.property_type]],
    ['Address', address || '—'],
    ['City', property.city],
    ['State or region', property.state_region ?? '—'],
    ['Country', property.country_code],
  ]
  return (
    <div className="space-y-6">
      <GlassCard className="p-5">
        <h2 className="text-lg font-semibold">Details</h2>
        <dl className="mt-4 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
          {rows.map(([label, value]) => (
            <div key={label}>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">{label}</dt>
              <dd className="break-words">{value}</dd>
            </div>
          ))}
        </dl>
      </GlassCard>
      <section aria-label="Balance" className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Balance</h2>
          <Link
            to="?tab=ledger"
            replace
            className="text-sm font-medium text-[#5385F7] hover:underline"
          >
            See the ledger
          </Link>
        </div>
        <BalanceCards propertyId={property.id} />
      </section>
    </div>
  )
}

export function PropertyDetailPage() {
  const { propertyId = '' } = useParams()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const me = useMe()
  const canWrite = me.data?.role === 'admin' || me.data?.role === 'property_manager'
  const tab = TABS.find((item) => item.key === searchParams.get('tab'))?.key ?? 'overview'

  const property = useQuery({
    queryKey: ['properties', 'detail', propertyId],
    queryFn: () => fetchProperty(propertyId),
    enabled: propertyId !== '',
    retry: false,
  })

  const back = (
    <Link
      to="/properties"
      className="inline-flex items-center gap-1 text-sm font-medium text-[#5385F7] hover:underline"
    >
      <ChevronLeft className="size-4" />
      Back to properties
    </Link>
  )

  if (property.isPending) {
    return (
      <div className="space-y-6">
        {back}
        <div role="status" aria-label="Loading property" className="space-y-3">
          <Skeleton className="h-10 w-72" />
          <Skeleton className="h-64 w-full" />
        </div>
      </div>
    )
  }
  if (property.isError) {
    const notFound = property.error instanceof ApiError && property.error.status === 404
    return (
      <div className="space-y-6">
        {back}
        <GlassCard>
          {notFound ? (
            <EmptyState
              icon={Building2}
              title="Property not found"
              description="It may have been removed, or it belongs to another workspace."
            />
          ) : (
            <ErrorState
              title="Could not load this property"
              description="Something went wrong while loading. You can try again."
              onRetry={() => property.refetch()}
            />
          )}
        </GlassCard>
      </div>
    )
  }

  const data = property.data
  let content: ReactNode
  if (tab === 'documents') content = <PropertyDocuments propertyId={data.id} />
  else if (tab === 'facts') content = <PropertyFacts propertyId={data.id} />
    else if (tab === 'ledger') content = <PropertyLedger propertyId={data.id} canWrite={canWrite} />
  else content = <Overview property={data} />

  return (
    <div className="space-y-6">
      {back}
      <section className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="break-words text-3xl font-semibold">{data.name}</h1>
          <p className="mt-2 flex flex-wrap items-center gap-3 text-muted-foreground">
            <span>{data.property_code}</span>
            <StatusBadge status={data.status} />
          </p>
          {me.data?.workspace.is_demo ? (
            <div className="mt-4">
              <DemoBadge />
            </div>
          ) : null}
        </div>
        {canWrite ? (
          <Button variant="outline" onClick={() => navigate(`/properties/${data.id}/edit`)}>
            Edit
          </Button>
        ) : null}
      </section>

      <nav aria-label="Property sections" className="flex flex-wrap gap-2 border-b border-border pb-3">
        {TABS.map((item) => (
          <Link
            key={item.key}
            to={`?tab=${item.key}`}
            replace
            aria-current={tab === item.key ? 'page' : undefined}
            className={cn(
              'rounded-lg px-4 py-2 text-sm font-medium transition-colors hover:bg-secondary',
              tab === item.key ? 'bg-secondary text-foreground' : 'text-muted-foreground',
            )}
          >
            {item.label}
          </Link>
        ))}
      </nav>

      {content}
    </div>
  )
}