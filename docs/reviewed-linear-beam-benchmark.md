# Reviewed linear beam benchmark

This optional, local prototype demonstrates a split between reviewed model inputs and numerical analysis. It is not a building solver, member design or code check. No proprietary product source is used.

- Inputs are explicit newtons and millimetres, with elastic modulus in N/mm² and section properties in mm² and mm⁴. No unit conversions, defaults for engineering dimensions, self-weight or load combinations. For the purely elastic numerical model Poisson's ratio is fixed at 0.30; these two planar bending checks depend on elastic modulus and the declared bending inertia.
- Supported studies: simply supported pin-and-roller beam with full-span downward uniform load, or fixed-free cantilever with a downward point load at the free end. Other support or load models, non-finite values, missing properties and large-deflection cases are refused. The L/50 threshold here is only a scope limit, not a design or serviceability limit.
- The solver is loaded on demand. Use optional MIT-licensed PyNiteFEA 3.1.0 with its dependencies in a separate environment. No project or solver report files are created; it reads stdin and prints JSON to stdout only when comparison with closed-form statics/elastic beam equations succeeds. Dependencies can use their ordinary font/config caches.

Example:

```sh
python3.12 -B archi/reviewed_linear_beam.py --confirm-reviewed-beam-benchmark <<'JSON'
{"profile":"reviewed-linear-beam-v1","units":{"force":"N","length":"mm"},"review":"confirmed_synthetic_linear_elastic","support":"pin_roller","span_mm":6000,"elastic_modulus_N_per_mm2":200000,"section":{"area_mm2":9000,"iy_mm4":100000000,"iz_mm4":100000000,"j_mm4":200000000},"load":{"type":"full_span_udl","downward_N_per_mm":10}}
JSON
```

The reference values are 30 kN at each support, 45 kN·m bending moment magnitude at midspan and 8.4375 mm downward deflection there. The second fixture checks 10 kN at the fixed support, a 30 kN·m fixed-end moment magnitude, and 4.5 mm free-end downward deflection. These are synthetic benchmarks only. They do not authorize design or construction decisions.
