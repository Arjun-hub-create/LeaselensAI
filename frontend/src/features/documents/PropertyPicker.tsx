import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2 } from 'lucide-react'
import { useState } from 'react'

import { GlassCard } from '@/components/GlassCard'
import { fetchProperties } from '@/features/properties/propertiesApi'

import { setDocumentProperty } from './reviewApi'
import { errorMessage } from './reviewText'

type PropertyPickerProps = {
  documentId: string
  propertyId: string | null
  canEdit: boolean
}

const PICKER_LIMIT = 100 // the API's largest page

export function PropertyPicker({ documentId, propertyId, canEdit }: PropertyPickerProps) {
  const queryClient = useQueryClient()
  const [error, setError] = useState<string | null>(null)

  const properties = useQuery({
    queryKey: ['properties', 'picker'],
    queryFn: () => fetchProperties({ q: '', limit: PICKER_LIMIT, offset: 0 }),
    retry: false,
  })

  const assign = useMutation({
    mutationFn: (next: string | null) => setDocumentProperty(documentId, next),
    onSuccess: () => {
      setError(null)
      void queryClient.invalidateQueries({ queryKey: ['documents'] })
    },
    onError: (failure) => setError(errorMessage(failure)),
  })

  const items = properties.data?.items ?? []
  const current = items.find((p) => p.id === propertyId)

  return (
    <GlassCard className="p-4">
      <div className="flex flex-wrap items-center gap-3">
        <Building2 className="size-5 text-[#5385F7]" aria-hidden="true" />
        <label htmlFor="document-property" className="text-sm font-medium">
          Property
        </label>
        {canEdit ? (
          <select
            id="document-property"
            value={propertyId ?? ''}
            onChange={(event) => assign.mutate(event.target.value === '' ? null : event.target.value)}
            disabled={assign.isPending || properties.isPending || properties.isError}
            className="h-10 min-w-56 rounded-xl border border-border bg-secondary px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value="">No property</option>
            {propertyId !== null && current === undefined ? (
              <option value={propertyId}>Assigned property</option>
            ) : null}
            {items.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.property_code}){p.status === 'active' ? '' : ` - ${p.status}`}
              </option>
            ))}
          </select>
        ) : (
          <span className="text-sm">
            {propertyId === null ? 'No property assigned' : (current?.name ?? 'Assigned property')}
          </span>
        )}
      </div>

      {canEdit ? (
        <p className="mt-2 text-xs text-muted-foreground">
          {propertyId === null
            ? 'An approved record is linked to the property chosen here. Choose it before approving.'
            : 'An approved record will be linked to this property.'}
        </p>
      ) : null}
      {properties.isError ? (
        <p className="mt-2 text-sm text-[#FF8A8A]">Could not load the list of properties.</p>
      ) : null}
      {properties.data && properties.data.total > PICKER_LIMIT ? (
        <p className="mt-2 text-xs text-muted-foreground">
          Showing the first {PICKER_LIMIT} of {properties.data.total} properties.
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="mt-2 text-sm text-[#FF8A8A]">
          {error}
        </p>
      ) : null}
    </GlassCard>
  )
}