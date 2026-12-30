import type {AutomationProjectV1, AutomationDiagramV1, AutomationCapabilityProfileV1} from '../src/index';
import {automationProjectV1Schema} from '../src/index';
// Compile the generated public API as a downstream client without Node types.
export function inspect(project: AutomationProjectV1, drawing: AutomationDiagramV1, profile: AutomationCapabilityProfileV1) {
  const controller = project.controllers[0];
  const task = controller?.resources[0]?.tasks[0];
  const period: number | undefined = task?.kind === 'cyclic' ? task.period_ms : undefined;
  const tag: string | null = controller?.io_modules[0]?.channels[0]?.tag_id ?? null;
  const text: string | undefined = project.program_units[0]?.body.text;
  const type = project.program_units[0]?.variables[0]?.type;
  const typeName: string | undefined = typeof type === 'string' ? type : undefined;
  const element: string | undefined = drawing.diagrams[0]?.symbols[0]?.element_id;
  const rule: 'default_value' | 'previous_value' = profile.semantics.omitted_block_input;
  const version: '1.0.0' = automationProjectV1Schema.properties.schema_version.const;
  return {period, tag, text, typeName, element, rule, version};
}
