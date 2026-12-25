import axe from 'axe-core'

/**
 * Runs the accessibility rules that work without a real browser and returns a readable line for each
 * problem found. Two rules are switched off because they cannot work in a fake browser: colour contrast
 * (nothing is drawn, so there are no colours to measure) and "everything must sit inside a landmark"
 * (a single component is not a whole page).
 */
export async function violations(container: Element): Promise<string[]> {
  const results = await axe.run(container, {
    rules: {
      'color-contrast': { enabled: false },
      region: { enabled: false },
    },
  })
  return results.violations.map((violation) => {
    const count = violation.nodes.length
    return `${violation.id}: ${violation.help} (${count} element${count === 1 ? '' : 's'})`
  })
}
