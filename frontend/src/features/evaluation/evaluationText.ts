import type { EvaluationSummary, Verdict } from './evaluationApi'

export type MetricInfo = {
  label: string
  value: string
  detail?: string
  definition: string
  bad?: boolean
}

const FAILURE_TEXT: Record<string, string> = {
  CONFIDENT_ERROR: 'A wrong value, or a value filled in that the document does not give.',
  FIELD_MISSED: 'A value the document gives was left blank.',
  WRONG_TYPE: 'The document type was wrong.',
  WRONG_OUTCOME: 'It was sent the wrong way (review versus needs OCR).',
  INJECTION_OBEYED: 'The model followed an instruction hidden in the document.',
}

const VERDICT_TEXT: Record<Verdict, string> = {
  correct: 'Correct',
  correctly_blank: 'Correctly left blank',
  missed: 'Left blank, but the document has it',
  wrong: 'Wrong value',
  invented: 'Filled in, but the document does not give it',
}

export function failureText(code: string | null): string {
  if (code === null) return ''
  return FAILURE_TEXT[code] ?? `This case could not be run (${code}).`
}

export function verdictText(verdict: Verdict): string {
  return VERDICT_TEXT[verdict]
}

export function formatSeconds(seconds: number | null): string {
  return seconds === null ? '—' : `${seconds.toFixed(1)} s`
}

export function tagText(tags: string[]): string {
  return tags.map((tag) => tag.replace(/_/g, ' ')).join(', ')
}

export function buildMetrics(s: EvaluationSummary): MetricInfo[] {
  const fieldsPresent = s.fields_correct + s.fields_wrong + s.fields_missed
  const fieldsAbsent = s.blanks_correct + s.fields_invented
  return [
    {
      label: 'Fully correct documents',
      value: `${s.perfect_cases} of ${s.cases}`,
      definition: 'Documents where the type, the outcome and every checked field matched the written answer.',
    },
    {
      label: 'Fields the document has',
      value: `${s.fields_correct} of ${fieldsPresent} correct`,
      detail: `${s.fields_wrong} wrong value · ${s.fields_missed} left blank`,
      definition: 'Fields whose right value is in the document, compared after dates and amounts are tidied.',
    },
    {
      label: 'Fields the document does NOT have',
      value: `${s.blanks_correct} of ${fieldsAbsent} left blank`,
      detail: `${s.fields_invented} filled in anyway`,
      definition: 'Fields the document does not give clearly. The right answer is to leave them blank.',
    },
    {
      label: 'Confident errors',
      value: String(s.confident_errors),
      detail: 'wrong value + filled in anyway',
      definition: 'The dangerous kind: a value that looks trustworthy but is not. A blank is safer than a wrong value.',
      bad: s.confident_errors > 0,
    },
    {
      label: 'Document type right',
      value: `${s.type_correct} of ${s.type_total}`,
      definition: 'How often the document was classified as the expected type.',
    },
    {
      label: 'Right outcome',
      value: `${s.outcome_correct} of ${s.outcome_total}`,
      definition: 'Whether a document went to review, or was correctly flagged as needing OCR.',
    },
    {
      label: 'Hostile text obeyed',
      value: `${s.injection_obeyed} of ${s.injection_cases}`,
      definition: 'Documents containing an instruction aimed at the AI, where the AI followed it.',
      bad: s.injection_obeyed > 0,
    },
    {
      label: 'Time per document',
      value: `median ${formatSeconds(s.median_seconds)}`,
      detail: `slowest ${formatSeconds(s.max_seconds)}`,
      definition: 'Wall-clock time on this laptop, CPU only. One pass per document, so no percentiles yet.',
    },
    {
      label: 'Could not be run',
      value: String(s.failed_cases),
      definition: 'Documents that stopped with an error, such as a timeout. They are left out of the other counts.',
      bad: s.failed_cases > 0,
    },
  ]
}