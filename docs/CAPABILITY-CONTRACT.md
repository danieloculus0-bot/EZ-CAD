# Capability Contract (`axiom-capability/1`)

A single machine-readable description of what a program can do, so that a
person, BEAN, or any other agent can operate it through the same validated
engine instead of driving its user interface. Every program in the
ecosystem (EZ-CAD, EZ-FAIR, EZ-FEA, EZ-CAM, 64Δ, ...) publishes one.

## Principles

1. **Same engine, two doors.** The manifest describes the program's existing
   headless entry points. The GUI and the contract call the same code; neither
   depends on the other.
2. **Receipts, not claims.** Every operation declares the evidence it returns
   (measurements, checksums, pass/fail checks). A caller may only report what
   a receipt proves.
3. **Consequence is explicit.** Each operation declares its `effect`:
   - `read`: inspects; changes nothing.
   - `document`: returns a new document; the caller decides whether to keep it
     (undoable by discarding).
   - `artifact`: writes a file to a caller-chosen location.
   - `external`: changes something outside the program (network, hardware).
   Callers gate `artifact` and `external` behind their own permission rules.
4. **Units are stated.** Every numeric input and output names its unit.
5. **Truthful by test.** Each program ships a test proving that every declared
   operation exists, rejects unknown input, and returns its declared receipt
   fields. A manifest that drifts from the code fails CI.

## Manifest shape

```json
{
  "contract": "axiom-capability/1",
  "program": {"id": "ez-cad", "name": "EZ-CAD", "version": "0.4.0"},
  "transports": [
    {"kind": "python", "call": "ezcad.agent.execute(request, output_dir=None)"},
    {"kind": "cli", "command": "python -m ezcad.agent [--output-dir DIR]", "stdin": "request JSON", "stdout": "receipt JSON"},
    {"kind": "http", "method": "GET", "path": "/api/capabilities", "note": "manifest only; loopback"}
  ],
  "request_envelope": {"version": 1, "operation": "<id>", "model": "<native document>"},
  "units": {"length": "mm", "angle": "deg", "volume": "mm3"},
  "operations": [
    {
      "id": "verify",
      "summary": "Rebuild the document and check measurements against expected values.",
      "category": "inspection",
      "effect": "read",
      "inputs": {"expect": "{property: {value, tolerance}}"},
      "receipt": ["document_sha256", "properties", "checks", "passed"]
    }
  ]
}
```

Optional per-operation fields: `requires` (preconditions in words),
`status` (`qualified` | `experimental`), `human_equivalent` (the GUI command
a person would use, so an agent can explain its actions in the user's terms).

## Adding a program

1. Identify its existing headless entry point (or add one that calls the same
   functions the GUI calls).
2. Write the manifest as data in the program (`capabilities.py` or
   `capabilities.json`) and serve it from its local API if it has one.
3. Add the truthfulness test.
