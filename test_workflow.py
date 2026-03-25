from neuroshell.workflows.legal import get_workflow

wf = get_workflow("client_intake")
result = wf.run({
    "client_name":  "John Smith",
    "client_email": "dishantdobariya91@gmail.com",
    "matter_type":  "immigration",
})

print(f"Workflow: {result.name}")
print(f"Success:  {result.success}")
print(f"Steps run: {result.steps_run}")
print(f"Steps OK:  {result.steps_ok}")
for output in result.outputs:
    print(f"  Step '{output['step']}': {output['status']}")