// Generated from versioned repository contract.

export interface PowerDiagramV1 {
  schema_version: "1.0.0";
  diagrams: {
    id: string;
    name: string;
    symbols: {
      id: string;
      element_id: string;
      symbol: string;
      x: number;
      y: number;
      rotation: number;
      mirror: boolean;
      side_anchors: {
        [k: string]: {
          x: number;
          y: number;
        };
      };
    }[];
    connections: {
      id: string;
      from_symbol_id: string;
      to_symbol_id: string;
      points: {
        x: number;
        y: number;
      }[];
    }[];
  }[];
}
