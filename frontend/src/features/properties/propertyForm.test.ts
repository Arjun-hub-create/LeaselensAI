import { describe, expect, it } from 'vitest'

import type { PropertyDetail } from './propertiesApi'
import {
  buildAddress,
  EMPTY_VALUES,
  propertyFormSchema,
  toCreateInput,
  toUpdateInput,
  valuesFromProperty,
} from './propertyForm'
import type { PropertyFormValues } from './propertyForm'

const original = {
  id: 'p-1',
  property_code: 'PROP-001',
  name: 'Greenwood Residency',
  property_type: 'residential',
  status: 'active',
  city: 'Pune',
  state_region: 'Maharashtra',
  country_code: 'IN',
  is_demo: false,
  address: { line1: '12 Example Road', postal_code: '411001', landmark: 'Near the park' },
} as PropertyDetail

const valid: PropertyFormValues = {
  ...EMPTY_VALUES,
  property_code: 'PROP-011',
  name: 'New House',
  city: 'Mysuru',
}

describe('propertyFormSchema', () => {
  it('accepts a complete set of values', () => {
    expect(propertyFormSchema.safeParse(valid).success).toBe(true)
  })

  it('trims whitespace', () => {
    const parsed = propertyFormSchema.parse({ ...valid, name: '  Green House  ', city: ' Pune ' })

    expect(parsed.name).toBe('Green House')
    expect(parsed.city).toBe('Pune')
  })

  it.each([
    ['property_code', ''],
    ['name', '   '],
    ['city', ''],
    ['property_code', 'x'.repeat(41)],
    ['name', 'x'.repeat(161)],
    ['country_code', 'IND'],
    ['country_code', '1A'],
    ['country_code', ''],
  ])('rejects %s = %j', (field, value) => {
    const result = propertyFormSchema.safeParse({ ...valid, [field]: value })

    expect(result.success).toBe(false)
    expect(result.error?.issues.some((issue) => issue.path[0] === field)).toBe(true)
  })

  it('accepts a country code in lower case, which the form upper-cases on saving', () => {
    expect(propertyFormSchema.safeParse({ ...valid, country_code: 'in' }).success).toBe(true)
  })

  it('refuses a property type that does not exist', () => {
    expect(propertyFormSchema.safeParse({ ...valid, property_type: 'castle' }).success).toBe(false)
  })
})

describe('buildAddress', () => {
  it('keeps only the lines that were filled in', () => {
    expect(buildAddress({ ...valid, address_line1: '1 Road', address_line2: '', postal_code: '' })).toEqual({
      line1: '1 Road',
    })
  })

  it('keeps address keys the form does not manage', () => {
    const address = buildAddress(valueOf(original), original.address)

    expect(address.landmark).toBe('Near the park')
    expect(address.line1).toBe('12 Example Road')
  })

  it('removes a managed line that was cleared, but still keeps the unmanaged ones', () => {
    const cleared = { ...valueOf(original), postal_code: '' }

    expect(buildAddress(cleared, original.address)).toEqual({
      line1: '12 Example Road',
      landmark: 'Near the park',
    })
  })
})

function valueOf(property: PropertyDetail): PropertyFormValues {
  return valuesFromProperty(property)
}

describe('valuesFromProperty', () => {
  it('maps a property into form values, with empty text for anything missing', () => {
    const values = valueOf({ ...original, state_region: null, address: {} } as PropertyDetail)

    expect(values.property_code).toBe('PROP-001')
    expect(values.state_region).toBe('')
    expect(values.address_line1).toBe('')
    expect(values.status).toBe('active')
  })
})

describe('toCreateInput', () => {
  it('builds the request, with a blank region sent as null and the country upper-cased', () => {
    const input = toCreateInput({ ...valid, country_code: 'in', state_region: '', address_line1: '1 Road' })

    expect(input).toEqual({
      property_code: 'PROP-011',
      name: 'New House',
      property_type: 'residential',
      address: { line1: '1 Road' },
      city: 'Mysuru',
      state_region: null,
      country_code: 'IN',
    })
  })
})

describe('toUpdateInput', () => {
  it('sends nothing when nothing changed', () => {
    expect(toUpdateInput(valueOf(original), original)).toEqual({})
  })

  it('sends only the fields that changed', () => {
    const changes = toUpdateInput({ ...valueOf(original), name: 'Greenwood Heights', status: 'archived' }, original)

    expect(changes).toEqual({ name: 'Greenwood Heights', status: 'archived' })
  })

  it('never includes the property code, which cannot be changed', () => {
    const changes = toUpdateInput({ ...valueOf(original), property_code: 'CHANGED', name: 'X' }, original)

    expect('property_code' in changes).toBe(false)
  })

  it('clears the region by sending null', () => {
    expect(toUpdateInput({ ...valueOf(original), state_region: '' }, original)).toEqual({ state_region: null })
  })

  it('upper-cases the country but does not call it a change when it is the same', () => {
    expect(toUpdateInput({ ...valueOf(original), country_code: 'in' }, original)).toEqual({})
    expect(toUpdateInput({ ...valueOf(original), country_code: 'gb' }, original)).toEqual({ country_code: 'GB' })
  })

  it('sends the whole address when one line changed, keeping the unmanaged keys', () => {
    const changes = toUpdateInput({ ...valueOf(original), address_line1: '99 New Road' }, original)

    expect(changes).toEqual({
      address: { line1: '99 New Road', postal_code: '411001', landmark: 'Near the park' },
    })
  })
})
