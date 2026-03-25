from neuroshell.sdk.python.client import NeuroShell

ns = NeuroShell()

# Test 1 — Find files
r1 = ns.find_files(".env")
print(f"Find files: {r1.success} — {r1.output.get('count', 0)} found")

# Test 2 — Run Python
r2 = ns.run_python("import platform; print(platform.system())")
print(f"Run python: {r2.success}")

# Test 3 — Batch
results = ns.batch().add("show files", "search web for AI news").run()
for i, r in enumerate(results):
    print(f"Batch {i+1}: {r.success} mode={r.mode}")

# Test 4 — Search web
r4 = ns.search_web("NeuroShell AI automation")
print(f"Web search: {r4.success}")

# Test 5 — Capabilities
caps = ns.capabilities()
print(f"Connectors: {caps.get('connectors', [])}")
print(f"Workflows:  {caps.get('workflows', [])[:3]}")

print("\nAll SDK tests complete!")