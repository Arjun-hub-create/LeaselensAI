import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { ErrorState, Skeleton } from '@/components/states'
import { Button } from '@/components/ui/button'
import { ApiError } from '@/lib/api'

import { propertyTypeLabels } from './demoProperties'
import {
  EMPTY_VALUES,
  PROPERTY_STATUSES,
  PROPERTY_TYPES,
  propertyFormSchema,
  toCreateInput,
  toUpdateInput,
  valuesFromProperty,
} from './propertyForm'
import type { PropertyFormValues } from './propertyForm'
import {
  createProperty,
  fetchProperty,
  updateProperty,
} from './propertiesApi'
import type { PropertyDetail } from './propertiesApi'

const inputClass =
  'mt-1 h-10 w-full rounded-xl border border-border bg-secondary px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60'

type TextFieldProps = {
  id: string
  label: string
  value: string
  required?: boolean
  disabled?: boolean
  maxLength?: number
  onChange: (value: string) => void
}

function TextField({
  id,
  label,
  value,
  required = false,
  disabled = false,
  maxLength,
  onChange,
}: TextFieldProps) {
  return (
    <div>
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <input
        id={id}
        value={value}
        required={required}
        disabled={disabled}
        maxLength={maxLength}
        onChange={(event) => onChange(event.target.value)}
        className={inputClass}
      />
    </div>
  )
}

export function PropertyFormPage() {
  const { propertyId } = useParams()
  const propertyQuery = useQuery({
    queryKey: ['property', propertyId],
    queryFn: () => {
      if (!propertyId) throw new Error('A property ID is required.')
      return fetchProperty(propertyId)
    },
    enabled: Boolean(propertyId),
    retry: false,
  })

  if (propertyId && propertyQuery.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-96 w-full" />
      </div>
    )
  }

  if (propertyId && (propertyQuery.isError || !propertyQuery.data)) {
    return (
      <ErrorState
        title="Could not load property"
        description="Something went wrong while loading this property. You can try again."
        onRetry={() => void propertyQuery.refetch()}
      />
    )
  }

  return (
    <PropertyEditor
      key={propertyId ?? 'new'}
      property={propertyQuery.data}
    />
  )
}

function PropertyEditor({ property }: { property?: PropertyDetail }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [values, setValues] = useState<PropertyFormValues>(() =>
    property ? valuesFromProperty(property) : { ...EMPTY_VALUES },
  )
  const [validationError, setValidationError] = useState<string | null>(null)

  const save = useMutation({
    mutationFn: async (submitted: PropertyFormValues) => {
      if (!property) return createProperty(toCreateInput(submitted))
      const changes = toUpdateInput(submitted, property)
      if (Object.keys(changes).length === 0) return property
      return updateProperty(property.id, changes)
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['properties'] })
      navigate('/properties')
    },
  })

  function setField<K extends keyof PropertyFormValues>(
    field: K,
    value: PropertyFormValues[K],
  ) {
    setValues((current) => ({ ...current, [field]: value }))
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const parsed = propertyFormSchema.safeParse(values)
    if (!parsed.success) {
      setValidationError(parsed.error.issues[0]?.message ?? 'Check the values you entered.')
      return
    }
    setValidationError(null)
    save.mutate(parsed.data)
  }

  const saveError = save.isError
    ? save.error instanceof ApiError
      ? save.error.message
      : 'Could not save the property. Check that the server is available.'
    : null

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <section>
        <Link to="/properties" className="text-sm text-muted-foreground hover:underline">
          Back to properties
        </Link>
        <h1 className="mt-3 text-3xl font-semibold">
          {property ? 'Edit property' : 'Add property'}
        </h1>
        <p className="mt-2 text-muted-foreground">
          {property ? 'Update the property details.' : 'Enter the details for the new property.'}
        </p>
      </section>

      <form onSubmit={onSubmit} className="space-y-6 rounded-2xl border border-border bg-card/80 p-6">
        <section className="grid gap-4 sm:grid-cols-2">
          <TextField
            id="property-code"
            label="Property code"
            value={values.property_code}
            required
            disabled={Boolean(property) || save.isPending}
            maxLength={40}
            onChange={(value) => setField('property_code', value)}
          />
          <TextField
            id="property-name"
            label="Property name"
            value={values.name}
            required
            disabled={save.isPending}
            maxLength={160}
            onChange={(value) => setField('name', value)}
          />
          <div>
            <label htmlFor="property-type" className="text-sm font-medium">
              Property type
            </label>
            <select
              id="property-type"
              value={values.property_type}
              disabled={save.isPending}
              onChange={(event) =>
                setField('property_type', event.target.value as PropertyFormValues['property_type'])
              }
              className={inputClass}
            >
              {PROPERTY_TYPES.map((type) => (
                <option key={type} value={type}>
                  {propertyTypeLabels[type]}
                </option>
              ))}
            </select>
          </div>
          {property ? (
            <div>
              <label htmlFor="property-status" className="text-sm font-medium">
                Status
              </label>
              <select
                id="property-status"
                value={values.status ?? property.status}
                disabled={save.isPending}
                onChange={(event) =>
                  setField('status', event.target.value as NonNullable<PropertyFormValues['status']>)
                }
                className={inputClass}
              >
                {PROPERTY_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {status[0].toUpperCase() + status.slice(1)}
                  </option>
                ))}
              </select>
            </div>
          ) : null}
        </section>

        <section className="space-y-4">
          <h2 className="text-lg font-semibold">Location</h2>
          <TextField
            id="address-line1"
            label="Address line 1"
            value={values.address_line1}
            disabled={save.isPending}
            maxLength={200}
            onChange={(value) => setField('address_line1', value)}
          />
          <TextField
            id="address-line2"
            label="Address line 2"
            value={values.address_line2}
            disabled={save.isPending}
            maxLength={200}
            onChange={(value) => setField('address_line2', value)}
          />
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField
              id="city"
              label="City"
              value={values.city}
              required
              disabled={save.isPending}
              maxLength={100}
              onChange={(value) => setField('city', value)}
            />
            <TextField
              id="state-region"
              label="State / region"
              value={values.state_region}
              disabled={save.isPending}
              maxLength={100}
              onChange={(value) => setField('state_region', value)}
            />
            <TextField
              id="postal-code"
              label="Postal code"
              value={values.postal_code}
              disabled={save.isPending}
              maxLength={20}
              onChange={(value) => setField('postal_code', value)}
            />
            <TextField
              id="country-code"
              label="Country code"
              value={values.country_code}
              required
              disabled={save.isPending}
              maxLength={2}
              onChange={(value) => setField('country_code', value)}
            />
          </div>
        </section>

        {validationError || saveError ? (
          <p role="alert" className="text-sm text-destructive">
            {validationError ?? saveError}
          </p>
        ) : null}

        <div className="flex justify-end gap-3">
          <Button type="button" variant="outline" disabled={save.isPending} onClick={() => navigate('/properties')}>
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? 'Saving...' : property ? 'Save changes' : 'Create property'}
          </Button>
        </div>
      </form>
    </div>
  )
}
