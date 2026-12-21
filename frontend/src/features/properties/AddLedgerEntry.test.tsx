import { fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { makeApiError } from '@/test/apiError'
import { renderWithProviders } from '@/test/render'

import { AddLedgerEntry } from './AddLedgerEntry'
import { addLedgerEntry } from './ledgerApi'
import type { LedgerEntry } from './ledgerApi'

vi.mock('./ledgerApi', () => ({ addLedgerEntry: vi.fn() }))

const AMOUNT_ERROR = 'Enter digits only, like 42000 or 42000.50 (at most two decimals).'

function show() {
  const onDone = vi.fn()
  const onCancel = vi.fn()
  const user = userEvent.setup()
  renderWithProviders(
    <AddLedgerEntry propertyId="prop-1" defaultCurrency="INR" onDone={onDone} onCancel={onCancel} />,
  )
  return { user, onDone, onCancel }
}

describe('AddLedgerEntry', () => {
  it('starts as a charge in the default currency, and says entries cannot be edited', () => {
    show()

    expect(screen.getByLabelText('Entry type')).toHaveValue('charge')
    expect(screen.getByLabelText('Currency')).toHaveValue('INR')
    expect(screen.getByText(/cannot be edited or deleted afterwards/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Effect on the balance')).not.toBeInTheDocument()
  })

  it('refuses an empty amount and sends nothing', async () => {
    const { user } = show()

    await user.click(screen.getByRole('button', { name: 'Add entry' }))

    expect(await screen.findByText(AMOUNT_ERROR)).toBeInTheDocument()
    expect(addLedgerEntry).not.toHaveBeenCalled()
  })

  it.each(['abc', '0', '10.999'])('refuses the amount %s', async (amount) => {
    const { user } = show()

    await user.type(screen.getByLabelText('Amount'), amount)
    await user.click(screen.getByRole('button', { name: 'Add entry' }))

    expect(await screen.findByText(/Enter digits only|must be above zero/)).toBeInTheDocument()
    expect(addLedgerEntry).not.toHaveBeenCalled()
  })

  it('asks for a direction when the entry is an adjustment', async () => {
    const { user } = show()

    await user.selectOptions(screen.getByLabelText('Entry type'), 'adjustment')
    expect(screen.getByLabelText('Effect on the balance')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Amount'), '500')
    await user.click(screen.getByRole('button', { name: 'Add entry' }))

    expect(
      await screen.findByText('Choose whether the adjustment increases or decreases the balance.'),
    ).toBeInTheDocument()
    expect(addLedgerEntry).not.toHaveBeenCalled()
  })

  it('sends a valid charge exactly, with the amount as text, and then closes', async () => {
    vi.mocked(addLedgerEntry).mockResolvedValue({} as LedgerEntry)
    const { user, onDone } = show()

    await user.type(screen.getByLabelText('Amount'), '25000')
    fireEvent.change(screen.getByLabelText('Due date (optional)'), { target: { value: '2026-12-01' } })
    await user.type(screen.getByLabelText('Reference (optional)'), 'TEST-RENT-1')
    await user.click(screen.getByRole('button', { name: 'Add entry' }))

    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(addLedgerEntry).toHaveBeenCalledWith('prop-1', {
      entry_type: 'charge',
      amount: '25000',
      currency_code: 'INR',
      due_date: '2026-12-01',
      reference: 'TEST-RENT-1',
    })
  })

  it('sends a payment in upper-case currency with no due date', async () => {
    vi.mocked(addLedgerEntry).mockResolvedValue({} as LedgerEntry)
    const { user, onDone } = show()

    await user.selectOptions(screen.getByLabelText('Entry type'), 'payment')
    expect(screen.queryByLabelText('Due date (optional)')).not.toBeInTheDocument()
    await user.clear(screen.getByLabelText('Currency'))
    await user.type(screen.getByLabelText('Currency'), 'usd')
    await user.type(screen.getByLabelText('Amount'), '100.50')
    await user.click(screen.getByRole('button', { name: 'Add entry' }))

    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(addLedgerEntry).toHaveBeenCalledWith('prop-1', {
      entry_type: 'payment',
      amount: '100.50',
      currency_code: 'USD',
    })
  })

  it('sends an adjustment with its direction', async () => {
    vi.mocked(addLedgerEntry).mockResolvedValue({} as LedgerEntry)
    const { user, onDone } = show()

    await user.selectOptions(screen.getByLabelText('Entry type'), 'adjustment')
    await user.selectOptions(screen.getByLabelText('Effect on the balance'), 'decrease')
    await user.type(screen.getByLabelText('Amount'), '500')
    await user.click(screen.getByRole('button', { name: 'Add entry' }))

    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(addLedgerEntry).toHaveBeenCalledWith('prop-1', {
      entry_type: 'adjustment',
      direction: 'decrease',
      amount: '500',
      currency_code: 'INR',
    })
  })

  it('shows the server message and stays open when the server refuses the entry', async () => {
    vi.mocked(addLedgerEntry).mockRejectedValue(await makeApiError(403, 'You do not have permission to do that.'))
    const { user, onDone } = show()

    await user.type(screen.getByLabelText('Amount'), '25000')
    await user.click(screen.getByRole('button', { name: 'Add entry' }))

    expect(await screen.findByText('You do not have permission to do that.')).toBeInTheDocument()
    expect(onDone).not.toHaveBeenCalled()
  })

  it('can be cancelled', async () => {
    const { user, onCancel } = show()

    await user.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(onCancel).toHaveBeenCalled()
    expect(addLedgerEntry).not.toHaveBeenCalled()
  })
})
