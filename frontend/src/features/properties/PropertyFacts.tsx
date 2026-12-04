import { useQuery } from '@tanstack/react-query'
import { FileCheck2, Info } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

import { GlassCard } from '@/components/GlassCard'
import { ErrorState, Skeleton } from '@/components/states'
import { cn } from '@/lib/utils'

import { endStatus, formatDate, formatMoney } from './detailText'
import type { EndTone } from './detailText'
import { fetchFacts } from './factsApi'

const TONE_CLASS: Record<EndTone, string> = {
  ended: 'bg-[#FF8A8A]/15 text-[#FF8A8A]',
  soon: 'bg-[#F97D0B]/20 text-[#FFA552]',
  ok: 'bg-[#0DBD9E]/15 text-[#3FE0C2]',
}

type FactCardProps = {
  title: string
  days: number
  details: [label: string, value: string][]
  approvedAt: string
  approvedBy: string | null
  documentId: string
}

function FactCard({ title, days, details, approvedAt, approvedBy, documentId }: FactCardProps) {
  const status = endStatus(days)
  return (
    <li className="rounded-xl border border-border bg-secondary/30 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="break-words font-medium">{title}</p>
        <span className={cn('shrink-0 rounded-full px-3 py-1 text-xs font-medium', TONE_CLASS[status.tone])}>
          {status.label}
        </span>
      </div>
      <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
        {details.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs uppercase tracking-wide text-muted-foreground">{label}</dt>
            <dd className="break-words">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        <span>
          Approved{approvedBy ? ` by ${approvedBy}` : ''} on {formatDate(approvedAt)}
        </span>
        <Link
          to={`/documents/${documentId}/review`}
          className="font-medium text-[#5385F7] hover:underline"
        >
          Source document
        </Link>
      </p>
    </li>
  )
}

function Section({
  title,
  empty,
  count,
  children,
}: {
  title: string
  empty: string
  count: number
  children: ReactNode
}) {
  return (
    <GlassCard className="p-5">
      <h3 className="flex items-center gap-2 text-lg font-semibold">
        <FileCheck2 className="size-5 text-[#0DBD9E]" aria-hidden="true" />
        {title}
      </h3>
      {count === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">{empty}</p>
      ) : (
        <ul className="mt-4 space-y-3">{children}</ul>
      )}
    </GlassCard>
  )
}

export function PropertyFacts({ propertyId }: { propertyId: string }) {
  const query = useQuery({
    queryKey: ['facts', propertyId],
    queryFn: () => fetchFacts(propertyId),
    retry: false,
  })

  if (query.isPending) {
    return (
      <div className="space-y-3" role="status" aria-label="Loading approved facts">
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-32 w-full" />
      </div>
    )
  }
  if (query.isError) {
    return (
      <GlassCard>
        <ErrorState
          title="Could not load approved facts"
          description="Something went wrong while loading. You can try again."
          onRetry={() => query.refetch()}
        />
      </GlassCard>
    )
  }

  const facts = query.data
  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2 rounded-xl border border-border bg-secondary/40 p-4 text-sm">
        <Info className="mt-0.5 size-4 shrink-0 text-[#5385F7]" />
        <p>
          These facts come from documents that a person reviewed and approved. Values the AI suggested
          but nobody approved are not shown here.
        </p>
      </div>

      <Section
        title="Leases"
        count={facts.leases.length}
        empty="No approved leases yet. Approve a reviewed lease that is assigned to this property and it will appear here."
      >
        {facts.leases.map((lease) => (
          <FactCard
            key={lease.id}
            title={`Lease ${lease.lease_reference}`}
            days={lease.days_remaining}
            documentId={lease.source_document_id}
            approvedAt={lease.approved_at}
            approvedBy={lease.approved_by_name}
            details={[
              ['Start date', formatDate(lease.start_date)],
              ['End date', formatDate(lease.end_date)],
              ['Monthly rent', formatMoney(lease.rent_amount, lease.currency_code)],
              [
                'Notice period',
                lease.notice_period_days === null ? 'Not stated' : `${lease.notice_period_days} days`,
              ],
            ]}
          />
        ))}
      </Section>

      <Section
        title="Insurance policies"
        count={facts.insurance_policies.length}
        empty="No approved insurance policies yet."
      >
        {facts.insurance_policies.map((policy) => (
          <FactCard
            key={policy.id}
            title={`Policy ${policy.policy_number}`}
            days={policy.days_remaining}
            documentId={policy.source_document_id}
            approvedAt={policy.approved_at}
            approvedBy={policy.approved_by_name}
            details={[
              ['Insurer', policy.provider_name],
              ['Coverage starts', formatDate(policy.coverage_start_date)],
              ['Coverage ends', formatDate(policy.coverage_end_date)],
              ['Coverage', policy.coverage_summary ?? 'Not stated'],
            ]}
          />
        ))}
      </Section>

      <Section
        title="Compliance certificates"
        count={facts.compliance_records.length}
        empty="No approved compliance certificates yet."
      >
        {facts.compliance_records.map((record) => (
          <FactCard
            key={record.id}
            title={`${record.record_type} ${record.reference_number}`}
            days={record.days_remaining}
            documentId={record.source_document_id}
            approvedAt={record.approved_at}
            approvedBy={record.approved_by_name}
            details={[
              ['Issued', formatDate(record.issued_at)],
              ['Expires', formatDate(record.expires_at)],
            ]}
          />
        ))}
      </Section>
    </div>
  )
}