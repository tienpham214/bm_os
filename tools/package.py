import pathlib,zipfile,hashlib
root=pathlib.Path(__file__).resolve().parent.parent
output=root/"output";output.mkdir(exist_ok=True)
target=output/"BM_OLS_Manager_Pro_V2.0_Independent_RC1_FULL.zip"
exclude={"node_modules",".git","__pycache__","output",".venv",".pytest_cache"}
with zipfile.ZipFile(target,"w",zipfile.ZIP_DEFLATED,compresslevel=8) as z:
    for p in sorted(root.rglob("*")):
        rel=p.relative_to(root)
        if p.is_file() and not any(s in exclude for s in rel.parts) and not p.is_symlink():z.write(p,"BM_OLS_Independent/"+str(rel))
(output/"SHA256SUMS.txt").write_text(hashlib.sha256(target.read_bytes()).hexdigest()+"  "+target.name+"\n")
print(target)
