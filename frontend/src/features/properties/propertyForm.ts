import { z } from 'zod'

import type { PropertyStatus } from '@/components/StatusBadge'

import type { PropertyType } from './demoProperties'
import type { PropertyCreateInput, PropertyDetail, PropertyUpdateInput } from './propertiesApi'

export const PROPERTY_TYPES: PropertyType[] = ['residential', 'commercial', 'mixed_use', 'other']
export const PROPERTY_STATUSES: PropertyStatus[] = ['active', 'inactive', 'archived']

const MAX_LINE = 200

// These mirror the server's limits. The server repeats every check and has the final say.
export const propertyFormSchema = z.object({
  property_code: z
    .string()
    .trim()
    .min(1, 'Enter a property code.')
    .max(40, 'Use at most 40 characters.'),
  name: z.string().trim().min(1, 'Enter a name.').max(160, 'Use at most 160 characters.'),
  property_type: z.enum(['residential', 'commercial', 'mixed_use', 'other']),
  status: z.enum(['active', 'inactive', 'archived']).optional(),
  address_line1: z.string().trim().max(MAX_LINE, `Use at most ${MAX_LINE} characters.`),
  address_line2: z.string().trim().max(MAX_LINE, `Use at most ${MAX_LINE} characters.`),
  postal_code: z.string().trim().max(20, 'Use at most 20 characters.'),
  city: z.string().trim().min(1, 'Enter a city.').max(100, 'Use at most 100 characters.'),
  state_region: z.string().trim().max(100, 'Use at most 100 characters.'),
  country_code: z
    .string()
    .trim()
    .regex(/^[A-Za-z]{2}$/, 'Use a two-letter country code, for example IN.'),
})

export type PropertyFormValues = z.infer<typeof propertyFormSchema>

export const EMPTY_VALUES: PropertyFormValues = {
  property_code: '',
  name: '',
  property_type: 'residential',
  address_line1: '',
  address_line2: '',
  postal_code: '',
  city: '',
  state_region: '',
  country_code: 'IN',
}

// The address keys this form manages. Any other key already stored is left alone.
const ADDRESS_FIELDS = [
  ['line1', 'address_line1'],
  ['line2', 'address_line2'],
  ['postal_code', 'postal_code'],
] as const

export function valuesFromProperty(property: PropertyDetail): PropertyFormValues {
  return {
    property_code: property.property_code,
    name: property.name,
    property_type: property.property_type,
    status: property.status,
    address_line1: property.address.line1 ?? '',
    address_line2: property.address.line2 ?? '',
    postal_code: property.address.postal_code ?? '',
    city: property.city,
    state_region: property.state_region ?? '',
    country_code: property.country_code,
  }
}

/** The address to save: the form's fields, plus any other keys that were already stored. */
export function buildAddress(
  values: PropertyFormValues,
  existing: Record<string, string> = {},
): Record<string, string> {
  const managed = new Set<string>(ADDRESS_FIELDS.map(([key]) => key))
  const kept = Object.entries(existing).filter(([key]) => !managed.has(key))
  const entered = ADDRESS_FIELDS.flatMap(([key, field]): [string, string][] =>
    values[field] === '' ? [] : [[key, values[field]]],
  )
  return Object.fromEntries([...kept, ...entered])
}

function stable(address: Record<string, string>): string {
  return JSON.stringify(Object.entries(address).sort(([a], [b]) => a.localeCompare(b)))
}

export function toCreateInput(values: PropertyFormValues): PropertyCreateInput {
  return {
    property_code: values.property_code,
    name: values.name,
    property_type: values.property_type,
    address: buildAddress(values),
    city: values.city,
    state_region: values.state_region === '' ? null : values.state_region,
    country_code: values.country_code.toUpperCase(),
  }
}

/** Only the fields that really changed. An empty object means there is nothing to save. */
export function toUpdateInput(
  values: PropertyFormValues,
  original: PropertyDetail,
): PropertyUpdateInput {
  const changes: PropertyUpdateInput = {}
  if (values.name !== original.name) changes.name = values.name
  if (values.property_type !== original.property_type) changes.property_type = values.property_type
  if (values.city !== original.city) changes.city = values.city
  const region = values.state_region === '' ? null : values.state_region
  if (region !== original.state_region) changes.state_region = region
  const country = values.country_code.toUpperCase()
  if (country !== original.country_code) changes.country_code = country
  if (values.status !== undefined && values.status !== original.status) {
    changes.status = values.status
  }
  const address = buildAddress(values, original.address)
  if (stable(address) !== stable(original.address)) changes.address = address
  return changes
}