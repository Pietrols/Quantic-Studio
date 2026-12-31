// Generated from versioned repository contract.

/**
 * CC-24 header of a waveform file. Data is little-endian binary64, one row per instant: time in seconds, then one column per signal. Two rows with one time are the values before and after a jump.
 */
export interface SimulationWaveformHeaderV1 {
  schema_version: "1.0.0";
  status: "running" | "complete" | "partial" | "failed";
  /**
   * @minItems 1
   * @maxItems 2000
   */
  signals: [
    {
      label: string;
      source: string;
      unit: string;
    },
    ...{
      label: string;
      source: string;
      unit: string;
    }[]
  ];
  chunk_rows: number;
  rows: number;
  /**
   * @maxItems 1000000
   */
  chunks: {
    rows: number;
    crc32: number;
    start_s: number;
    stop_s: number;
  }[];
}

export const simulationWaveformHeaderV1Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "urn:quantic-studio:contracts:1.0.0:simulation:waveform-header",
  "title": "SimulationWaveformHeaderV1",
  "description": "CC-24 header of a waveform file. Data is little-endian binary64, one row per instant: time in seconds, then one column per signal. Two rows with one time are the values before and after a jump.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "status",
    "signals",
    "chunk_rows",
    "rows",
    "chunks"
  ],
  "properties": {
    "schema_version": {
      "const": "1.0.0"
    },
    "status": {
      "enum": [
        "running",
        "complete",
        "partial",
        "failed"
      ]
    },
    "signals": {
      "type": "array",
      "maxItems": 2000,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "label",
          "source",
          "unit"
        ],
        "properties": {
          "label": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200
          },
          "source": {
            "type": "string",
            "minLength": 1,
            "maxLength": 2000
          },
          "unit": {
            "type": "string",
            "minLength": 1,
            "maxLength": 60
          }
        }
      },
      "minItems": 1
    },
    "chunk_rows": {
      "type": "integer",
      "minimum": 1,
      "maximum": 1048576
    },
    "rows": {
      "type": "integer",
      "minimum": 0
    },
    "chunks": {
      "type": "array",
      "maxItems": 1000000,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "rows",
          "crc32",
          "start_s",
          "stop_s"
        ],
        "properties": {
          "rows": {
            "type": "integer",
            "minimum": 1
          },
          "crc32": {
            "type": "integer",
            "minimum": 0,
            "maximum": 4294967295
          },
          "start_s": {
            "type": "number"
          },
          "stop_s": {
            "type": "number"
          }
        }
      }
    }
  }
} as const;
