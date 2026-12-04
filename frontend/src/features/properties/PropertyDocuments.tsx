import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, FileText } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { DocumentStatusBadge } from '@/components/DocumentStatusBadge'
import { GlassCard } from '@/components/GlassCard'
import { EmptyState, ErrorState, Skeleton } from '@/components/states'
import { Button } from '@/components/ui/button'
import { documentTypeLabels } from '@/features/documents/demoDocuments'
import { fetchDocuments, formatFileSize } from '@/features/documents/documentsApi'

import { formatDate } from './detailText'

const PAGE_SIZE = 25

export function PropertyDocuments({ propertyId }: { propertyId: string }) {
  const [offset, setOffset] = useState(0)
  const query = useQuery({
    queryKey: ['documents', 'property', propertyId, offset],
    queryFn: () => fetchDocuments({ q: '', propertyId, limit: PAGE_SIZE, offset }),
    placeholderData: keepPreviousData,
    retry: false,
  })
  const data = query.data

  if (query.isError && !data) {
    return (
      <GlassCard>
        <ErrorState
          title="Could not load documents"
          description="Something went wrong while loading. You can try again."
          onRetry={() => query.refetch()}
        />
      </GlassCard>
    )
  }
  if (!data) {
    return (
      <div className="space-y-3" role="status" aria-label="Loading documents">
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-12 w-full" />
      </div>
    )
  }
  if (data.total === 0) {
    return (
      <GlassCard>
        <EmptyState
          icon={FileText}
          title="No documents linked to this property"
          description="Upload a PDF on the Documents page, then choose this property at the top of its Review screen."
          action={
            <Link to="/documents" className="text-sm font-medium text-[#5385F7] hover:underline">
              Go to Documents
            </Link>
          }
        />
      </GlassCard>
    )
  }

  const from = data.offset + 1
  const to = data.offset + data.items.length
  return (
    <GlassCard>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-sm">
          <caption className="sr-only">Documents linked to this property</caption>
          <thead>
            <tr className="border-b border-border text-xs uppercase tracking-wide text-muted-foreground">
              <th scope="col" className="px-4 py-3 text-left font-medium">File</th>
              <th scope="col" className="px-4 py-3 text-left font-medium">Type</th>
              <th scope="col" className="px-4 py-3 text-left font-medium">Uploaded</th>
              <th scope="col" className="px-4 py-3 text-left font-medium">Status</th>
              <th scope="col" className="px-4 py-3 text-left font-medium">Open</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((d) => (
              <tr key={d.id} className="border-b border-border/60 last:border-0 hover:bg-secondary/40">
                <td className="max-w-72 px-4 py-3">
                  <p className="break-words font-medium">{d.original_filename}</p>
                  <p className="text-xs text-muted-foreground">{formatFileSize(d.file_size_bytes)}</p>
                </td>
                <td className="px-4 py-3">{documentTypeLabels[d.document_type]}</td>
                <td className="px-4 py-3">{formatDate(d.created_at)}</td>
                <td className="px-4 py-3">
                  <DocumentStatusBadge status={d.status} />
                </td>
                <td className="px-4 py-3">
                  <Link
                    to={`/documents/${d.id}/review`}
                    aria-label={`Open ${d.original_filename}`}
                    className="font-medium text-[#5385F7] hover:underline"
                  >
                    {d.status === 'needs_review' ? 'Review' : 'View'}
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between gap-3 border-t border-border p-4">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          Showing {from}–{to} of {data.total}
        </p>
        <div className="flex gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            disabled={offset === 0}
            aria-label="Previous page"
          >
            <ChevronLeft className="size-4" />
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setOffset(offset + PAGE_SIZE)}
            disabled={to >= data.total}
            aria-label="Next page"
          >
            <ChevronRight className="size-4" />
          </Button>
        </div>
      </div>
    </GlassCard>
  )
}