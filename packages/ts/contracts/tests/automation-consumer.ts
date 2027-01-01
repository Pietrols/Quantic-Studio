import type {AutomationProjectV1, AutomationDiagramV1, AutomationCapabilityProfileV1} from '../src/index';
import {automationProjectV1Schema} from '../src/index';
// Compile the generated public API as a downstream client without Node types.
export function inspect(project: AutomationProjectV1, drawing: AutomationDiagramV1, profile: AutomationCapabilityProfileV1) {
  const controller = project.controllers[0];
  const task = controller?.resources[0]?.tasks[0];
  const period: number | undefined = task?.kind === 'cyclic' ? task.period_ms : undefined;
  const tag: string | null = controller?.io_modules[0]?.channels[0]?.tag_id ?? null;
  const body = project.program_units[0]?.body;
  const text: string | undefined = body?.language === 'st' ? body.text : undefined;
  const first = body?.language === 'ld' ? body.rungs[0]?.outputs[0] : undefined;
  const coil: 'normal' | 'negated' | 'set' | 'reset' | undefined = first && 'coil' in first ? first.coil : undefined;
  const filter: number | undefined = controller?.io_modules[0]?.channels[0]?.filter_ms;
  const type = project.program_units[0]?.variables[0]?.type;
  const typeName: string | undefined = typeof type === 'string' ? type : undefined;
  const element: string | undefined = drawing.diagrams[0]?.symbols[0]?.element_id;
  const rule: 'default_value' | 'previous_value' = profile.semantics.omitted_block_input;
  const versions: readonly ['1.0.0', '1.1.0'] = automationProjectV1Schema.properties.schema_version.enum;
  return {period, tag, text, typeName, element, rule, coil, filter, versions};
}
