"""Minimal independent R2010 tag reader for test outputs (no writer imports)."""
def entities(raw):
    lines = raw.decode("utf-8").splitlines()
    assert len(lines)%2 == 0
    tags = [(int(a),b.strip()) for a,b in zip(lines[::2],lines[1::2])]
    for key,value in (("$INSUNITS", "4"),("$TILEMODE","0")):
        assert tags[tags.index((9,key))+1][1] == value
    # Independent plot settings (not inferred from the model or filename).
    layouts=[]
    for i,row in enumerate(tags):
        if row != (0,"LAYOUT"):
            continue
        j = tags.index((100,"AcDbLayout"),i)
        if tags[j+1] == (1,"A101"):
            layouts.append(dict(tags[i:j]))
    plot, = layouts
    assert tuple(float(plot[k]) for k in (44,45,142,143,72,73)) == (420,297,1,1,1,0)
    i = tags.index((2,"ENTITIES"))+1
    while tags[i] != (0,"ENDSEC"):
        assert tags[i][0] == 0
        kind = tags[i][1]
        i += 1
        group = {}
        while tags[i][0] != 0:
            code,value = tags[i]
            group.setdefault(code,[]).append(value)
            i += 1
        yield kind,group
