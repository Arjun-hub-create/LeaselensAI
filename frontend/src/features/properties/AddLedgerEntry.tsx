import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import type { ReactNode } from 'react'
import { useForm, useWatch } from 'react-hook-form'

import { GlassCard } from '@/components/GlassCard'
import { Button } from '@/components/ui/button'
import { errorMessage } from '@/features/documents/reviewText'

import { addLedgerEntry } from './ledgerApi'
import type { LedgerEntryInput } from './ledgerApi'
import { emptyLedgerValues, ENTRY_TYPES, ledgerFormSchema, toLedgerInput } from './ledgerForm'
import type { LedgerFormValues } from './ledgerForm'

const INPUT_CLASS =
  'h-10 w-full rounded-xl border border-border bg-secondary px-3 text-sm outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring aria-[invalid=true]:border-[#FF8A8A]'

function describe(id: string, hasError: boolean) {
  return {
    'aria-invalid': hasError ? true : undefined,
    'aria-describedby': hasError ? `${id}-error` : undefined,
  }
}

type FieldProps = { id: string; label: string; error?: string; hint?: string; children: ReactNode }

function Field({ id, label, error, hint, children }: FieldProps) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {children}
      {hint && !error ? <p className="text-xs text-muted-foreground">{hint}</p> : null}
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-xs text-[#FF8A8A]">
          {error}
        </p>
      ) : null}
    </div>
  )
}

type AddLedgerEntryProps = {
  propertyId: string
  defaultCurrency: string
  onDone: () => void
  onCancel: () => void
}

export function AddLedgerEntry({ propertyId, defaultCurrency, onDone, onCancel }: AddLedgerEntryProps) {
  const queryClient = useQueryClient()
  const [serverError, setServerError] = useState<string | null>(null)

  const {
    register,
    handleSubmit,
    control,
    formState: { errors },
  } = useForm<LedgerFormValues>({
    resolver: zodResolver(ledgerFormSchema),
    defaultValues: emptyLedgerValues(defaultCurrency),
  })
  const entryType = useWatch({ control, name: 'entry_type' })

  const save = useMutation({
    mutationFn: (input: LedgerEntryInput) => addLedgerEntry(propertyId, input),
    onSuccess: async () => {
      // Covers the entries list, the balance cards here, and the balance on the Overview tab.
      await queryClient.invalidateQueries({ queryKey: ['ledger', propertyId] })
      onDone()
    },
    onError: (error) => setServerError(errorMessage(error)),
  })

  function onSubmit(values: LedgerFormValues) {
    setServerError(null)
    save.mutate(toLedgerInput(values))
  }

  return (
    <GlassCard className="p-5">
      <h3 className="text-lg font-semibold">Add a ledger entry</h3>
      <p className="mt-1 text-sm text-muted-foreground">
        An entry cannot be edited or deleted afterwards. If you make a mistake, add an adjustment to
        correct it.
      </p>

      <form onSubmit={handleSubmit(onSubmit)} noValidate className="mt-4 space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field id="entry-type" label="Entry type" error={errors.entry_type?.message}>
            <select
              id="entry-type"
              className={INPUT_CLASS}
              {...describe('entry-type', Boolean(errors.entry_type))}
              {...register('entry_type')}
            >
              {ENTRY_TYPES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>

          {entryType === 'adjustment' ? (
            <Field id="entry-direction" label="Effect on the balance" error={errors.direction?.message}>
              <select
                id="entry-direction"
                className={INPUT_CLASS}
                {...describe('entry-direction', Boolean(errors.direction))}
                {...register('direction')}
              >
                <option value="">Choose...</option>
                <option value="increase">Increase (the tenant owes more)</option>
                <option value="decrease">Decrease (the tenant owes less)</option>
              </select>
            </Field>
          ) : null}

          <Field
            id="entry-amount"
            label="Amount"
            error={errors.amount?.message}
            hint="Digits only, for example 42000 or 42000.50."
          >
            <input
              id="entry-amount"
              type="text"
              inputMode="decimal"
              autoComplete="off"
              className={INPUT_CLASS}
              {...describe('entry-amount', Boolean(errors.amount))}
              {...register('amount')}
            />
          </Field>

          <Field
            id="entry-currency"
            label="Currency"
            error={errors.currency_code?.message}
            hint="Three letters, for example INR."
          >
            <input
              id="entry-currency"
              type="text"
              maxLength={3}
              autoComplete="off"
              className={`${INPUT_CLASS} uppercase`}
              {...describe('entry-currency', Boolean(errors.currency_code))}
              {...register('currency_code')}
            />
          </Field>

          {entryType === 'charge' ? (
            <Field id="entry-due" label="Due date (optional)" error={errors.due_date?.message}>
              <input
                id="entry-due"
                type="date"
                className={INPUT_CLASS}
                {...describe('entry-due', Boolean(errors.due_date))}
                {...register('due_date')}
              />
            </Field>
          ) : null}

          <Field id="entry-reference" label="Reference (optional)" error={errors.reference?.message}>
            <input
              id="entry-reference"
              type="text"
              autoComplete="off"
              className={INPUT_CLASS}
              {...describe('entry-reference', Boolean(errors.reference))}
              {...register('reference')}
            />
          </Field>
        </div>

        <Field id="entry-description" label="Description (optional)" error={errors.description?.message}>
          <textarea
            id="entry-description"
            rows={2}
            className="w-full rounded-xl border border-border bg-secondary px-3 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring aria-[invalid=true]:border-[#FF8A8A]"
            {...describe('entry-description', Boolean(errors.description))}
            {...register('description')}
          />
        </Field>

        {serverError ? (
          <p role="alert" className="rounded-lg bg-[#FF8A8A]/10 p-3 text-sm text-[#FF8A8A]">
            {serverError}
          </p>
        ) : null}

        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? 'Saving...' : 'Add entry'}
          </Button>
          <Button type="button" variant="outline" onClick={onCancel} disabled={save.isPending}>
            Cancel
          </Button>
        </div>
      </form>
    </GlassCard>
  )
}