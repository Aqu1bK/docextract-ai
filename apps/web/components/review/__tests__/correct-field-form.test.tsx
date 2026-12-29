// docextract-ai/apps/web/components/review/__tests__/correct-field-form.test.tsx

import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { CorrectFieldForm } from '@/components/review/correct-field-form';

/**
 * CorrectFieldForm tests — the reviewer's correction input surface.
 *
 * Proves the four behaviors a reviewer depends on: the machine value is
 * prefilled as the starting point, the submission carries value + reason
 * to the parent's mutation, Cancel collapses the form, and the save
 * action is locked (and honestly labeled) while the mutation is in
 * flight. Also proves the browser's `required` constraint keeps an empty
 * correction from reaching the parent — a blank correction would clear
 * a field the reviewer did not intend to clear.
 */
describe('CorrectFieldForm', () => {
  const FIELD_ID = '21111111-1111-1111-1111-111111111111';

  function renderForm(overrides: { isPending?: boolean } = {}) {
    const onSubmit = vi.fn();
    const onCancel = vi.fn();
    const view = render(
      <CorrectFieldForm
        fieldId={FIELD_ID}
        currentValue="1250.00"
        onSubmit={onSubmit}
        onCancel={onCancel}
        {...overrides}
      />,
    );
    return { onSubmit, onCancel, view };
  }

  it('prefills the corrected value with the machine value', () => {
    renderForm();

    const valueInput = screen.getByLabelText('Corrected value');
    expect(valueInput).toHaveValue('1250.00');
    expect(screen.getByLabelText('Reason (optional)')).toHaveValue('');
  });

  it('submits the corrected value and reason upward', async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderForm();

    const reasonInput = screen.getByLabelText('Reason (optional)');
    await user.type(reasonInput, 'Total misread from the table footer');
    await user.click(screen.getByRole('button', { name: 'Save correction' }));

    expect(onSubmit).toHaveBeenCalledTimes(1);
    // RHF's handleSubmit forwards (values, event); assert the values
    // payload — the form's actual contract with the parent.
    expect(onSubmit.mock.calls[0][0]).toEqual({
      value: '1250.00',
      reason: 'Total misread from the table footer',
    });
  });

  it('cancel returns to the parent without submitting', async () => {
    const user = userEvent.setup();
    const { onCancel, onSubmit } = renderForm();

    await user.click(screen.getByRole('button', { name: 'Cancel' }));

    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('locks both buttons and relabels the save action while pending', () => {
    renderForm({ isPending: true });

    const saveButton = screen.getByRole('button', { name: 'Saving…' });
    expect(saveButton).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Save correction' })).not.toBeInTheDocument();
  });

  it('blocks an empty correction via the required constraint', async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderForm();

    const valueInput = screen.getByLabelText('Corrected value');
    await user.clear(valueInput);
    await user.click(screen.getByRole('button', { name: 'Save correction' }));

    // The HTML `required` constraint stops submission, so the parent's
    // mutation never sees an empty replacement value.
    expect(onSubmit).not.toHaveBeenCalled();
  });
});
