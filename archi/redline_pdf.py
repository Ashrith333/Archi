"""One stamped A101 source and bounded worker-facing plain Text annotations."""
import hashlib
import math
import re
import unicodedata

import fitz

MM=72/25.4
MAX_PDF=2*1024*1024
MAX_NOTES=8
MAX_TEXT=480
MAX_STREAM=256*1024
MAX_OBJECTS=144
WIDTH=420*MM
HEIGHT=297*MM
STAMP_BOX=(704,751,946,766)
REF=re.compile(r"([1-9][0-9]{0,3})\s+0\s+R",re.ASCII)
NUMBER=r"-?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
ARRAY=re.compile(r"\[\s*("+NUMBER+r")\s+("+NUMBER+r")\s+("+NUMBER+r")\s+("+NUMBER+r")\s*\]",re.ASCII)
SAFE_NAME=re.compile(r"/[A-Za-z][A-Za-z0-9_-]{0,36}",re.ASCII)
FONT_KEYS=re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,24}",re.ASCII)


class RedlineError(ValueError):
    """Static rejection; never echo uploaded bytes or metadata."""


def require(ok,message="This PDF contains objects outside the supported plain-note A101 format."):
    if not ok:
        raise RedlineError(message)


def page_geometry(page):
    r=page.mediabox
    require(not page.rotation and abs(r.width-WIDTH)<.03 and abs(r.height-HEIGHT)<.03
            and abs(r.x0)<.001 and abs(r.y0)<.001,
            "Use the original unrotated landscape A3 Redline-ready A101.")
    boxes=tuple(tuple(getattr(page,key)) for key in ("mediabox","cropbox","trimbox","bleedbox","artbox"))
    for box in boxes:
        require(all(abs(x-y)<.001 for x,y in zip(box,boxes[0])),
                "Page boxes differ from the untrimmed Redline-ready A101.")
    return boxes


def bitmap(page):
    return page.get_pixmap(matrix=fitz.Matrix(1,1),colorspace=fitz.csGRAY,alpha=False,annots=False)


def proof(page):
    boxes=page_geometry(page)
    body=page.read_contents()
    require(0<len(body)<=MAX_STREAM,"The source page content is not within the verified A101 limits.")
    image=bitmap(page)
    return boxes,hashlib.sha256(body).digest(),image.width,image.height,hashlib.sha256(image.samples).digest()


def printed_stamp(pin):
    return "REDLINE SOURCE "+hashlib.sha256(b"archi redline ready v1\0"+pin.encode("ascii")).hexdigest()[:32]


def stamp_pdf(source,pin):
    label=printed_stamp(pin)
    with fitz.open(stream=source,filetype="pdf") as doc:
        require(not doc.is_encrypted and len(doc)==1 and not doc.is_repaired)
        page=doc[0]
        page_geometry(page)
        require(not page.annot_xrefs() and not page.get_images() and page.get_drawings())
        clear=page.get_pixmap(clip=fitz.Rect(*STAMP_BOX),colorspace=fitz.csGRAY,alpha=False,annots=False)
        require(all(v==255 for v in clear.samples),"No verified blank title-block area is available for the redline source ID.")
        before=bitmap(page)
        require(page.insert_text((714,761),label,fontsize=7.5,fontname="hebo",color=(.13,.23,.25),overlay=True)==1)
        after=bitmap(page)
        require((before.width,before.height)==(after.width,after.height))
        changed=False
        for i,(a,b) in enumerate(zip(before.samples,after.samples)):
            if a==b: continue
            changed=True
            x,y=i%before.width,i//before.width
            require(STAMP_BOX[0]<=x<STAMP_BOX[2] and STAMP_BOX[1]<=y<STAMP_BOX[3])
        require(changed and label in page.get_text())
        data=doc.tobytes(garbage=4,deflate=True,no_new_id=True)
    with fitz.open(stream=data,filetype="pdf") as check:
        require(len(check)==1 and label in check[0].get_text() and not check[0].annot_xrefs())
        require(bitmap(check[0]).samples==after.samples)
    return data


class Walk:
    """Allow only explicit object roles in the effective final PDF graph."""
    def __init__(self,doc):
        self.d=doc
        self.used=set()
        self.appearances=set()

    def val(self,i,k):
        return self.d.xref_get_key(i,k)

    def keys(self,i,allowed,needed=()):
        keys=set(self.d.xref_get_keys(i))
        require(set(needed)<=keys<=set(allowed))
        return keys

    def take(self,i,stream=False):
        require(type(i) is int and 0<i<self.d.xref_length() and i not in self.used
                and self.d.xref_is_stream(i)==stream)
        self.used.add(i)

    def ref(self,i,k,optional=False):
        t,v=self.val(i,k)
        if t=="null" and optional:return None
        m=REF.fullmatch(v) if t=="xref" else None
        require(m is not None)
        return int(m[1])

    def refs(self,i,k,style="array",count=16):
        t,v=self.val(i,k)
        if style=="either" and t=="xref":return [self.ref(i,k)]
        require(t=="array" and v.startswith("[") and v.endswith("]"))
        inner=v[1:-1]
        refs=[int(x[1]) for x in REF.finditer(inner)]
        require(0<len(refs)<=count and len(set(refs))==len(refs) and not REF.sub("",inner).strip())
        return refs

    def shape(self,i,k,width,height):
        t,v=self.val(i,k)
        m=ARRAY.fullmatch(v) if t=="array" else None
        require(m is not None,"Every note or popup must have a bounded position on the paper.")
        a,b,c,d=map(float,m.groups())
        require(all(map(math.isfinite,(a,b,c,d))) and 0<=a<c<=width and 0<=b<d<=height,
                "Every note or popup must have a bounded position on the paper.")
        return a,b,c,d

    def stream(self,i,*,appearance=False):
        if appearance and i in self.appearances:return
        self.take(i,True)
        extra={"Type","Subtype","BBox","Matrix","FormType"} if appearance else set()
        self.keys(i,{"Length","Filter"}|extra,{"Length"})
        if appearance:
            require(self.val(i,"Type")==("name","/XObject") and self.val(i,"Subtype")==("name","/Form"))
        t,v=self.val(i,"Filter")
        require((t,v) in {("null","null"),("name","/FlateDecode"),("name","/ASCII85Decode")}
                or t=="array" and re.sub(r"\s+","",v)=="[/ASCII85Decode/FlateDecode]")
        raw=self.d.xref_stream(i)
        require(isinstance(raw,bytes) and len(raw)<=(8192 if appearance else MAX_STREAM))
        if appearance:self.appearances.add(i)

    def base(self,p):
        d=self.d
        require(not d.is_encrypted and not d.is_repaired and len(d)==1 and 2<=d.xref_length()<=MAX_OBJECTS)
        self.keys(-1,{"Size","Root","Info","ID","Prev"},{"Size","Root"})
        root=self.ref(-1,"Root")
        self.take(root)
        self.keys(root,{"Type","Pages"},{"Type","Pages"})
        require(root==d.pdf_catalog() and self.val(root,"Type")==("name","/Catalog"))
        pages=self.ref(root,"Pages")
        self.take(pages)
        self.keys(pages,{"Type","Count","Kids"},{"Type","Count","Kids"})
        require(self.val(pages,"Type")==("name","/Pages") and self.val(pages,"Count")==("int","1")
                and self.refs(pages,"Kids",count=1)==[p.xref])
        ix=p.xref
        self.take(ix)
        self.keys(ix,{"Type","Contents","Resources","MediaBox","Rotate","Parent","Annots",
                      "CropBox","TrimBox","BleedBox","ArtBox"},{"Type","Contents","Resources","MediaBox","Parent"})
        require(self.val(ix,"Type")==("name","/Page") and self.ref(ix,"Parent")==pages)
        boxes=page_geometry(p)
        contents=self.refs(ix,"Contents","either",count=8)
        require(contents==p.get_contents())
        for i in contents:self.stream(i)
        t,raw=self.val(ix,"Resources")
        pres=re.sub(r"/Font\s+"+REF.pattern,"",raw,count=1)
        proc=r"/ProcSet\s*\[\s*/PDF\s*/Text\s*/ImageB\s*/ImageC\s*/ImageI\s*\]"
        rest=re.sub(proc,"",pres,count=1)
        require(t=="dict" and re.sub(r"\s+","",rest)=="<<>>"
                and self.val(ix,"Resources/Font")[0]=="xref")
        fonts=self.ref(ix,"Resources/Font")
        self.take(fonts)
        keys=d.xref_get_keys(fonts)
        require(1<=len(keys)<=6 and all(FONT_KEYS.fullmatch(k) for k in keys))
        for k in keys:
            font=self.ref(fonts,k)
            self.take(font)
            self.keys(font,{"Type","Subtype","BaseFont","Encoding","Name"},{"Type","Subtype","BaseFont","Encoding"})
            require(self.val(font,"Type")==("name","/Font") and self.val(font,"Subtype")==("name","/Type1")
                    and self.val(font,"Encoding")==("name","/WinAnsiEncoding")
                    and self.val(font,"BaseFont") in {("name","/Helvetica"),("name","/Helvetica-Bold")})
            t,v=self.val(font,"Name")
            require(t=="null" or (t=="name" and bool(SAFE_NAME.fullmatch(v))))
        info=self.ref(-1,"Info",True)
        if info is not None:
            self.take(info)
            ordinary={"Title","Author","Subject","Keywords","Creator","Producer","CreationDate","ModDate","Trapped"}
            for key in self.keys(info,ordinary):
                t,v=self.val(info,key)
                require(t=="null" or (t=="string" and len(v)<=2048) or (key=="Trapped" and v in {"/True","/False","/Unknown"}))
        return boxes

    def notes(self,p):
        if self.val(p.xref,"Annots")[0]=="null":
            raise RedlineError("No supported plain Text notes were found on the Redline-ready A101.")
        ids=self.refs(p.xref,"Annots",count=2*MAX_NOTES)
        declared=[]
        for i in ids:
            self.take(i)
            t,v=self.val(i,"Subtype")
            require(t=="name" and v in {"/Text","/Popup"},
                    "Only plain PDF Text notes and their standard popups are supported.")
            declared.append((i,v))
        notes=[i for i,v in declared if v=="/Text"]
        popups={i for i,v in declared if v=="/Popup"}
        require(1<=len(notes)<=MAX_NOTES and len(popups)<=len(notes),"Use one to eight supported plain Text notes.")
        w,h=p.mediabox.width,p.mediabox.height
        result=[]
        for i in notes:
            keys=self.keys(i,{"Type","Subtype","Rect","C","Popup","P","F","Contents","Name","AP","NM",
                              "T","Subj","CreationDate","M","Open","CA"},{"Subtype","Rect","Contents"})
            require(self.val(i,"Type") in {("null","null"),("name","/Annot")}
                    and self.ref(i,"P",True) in (None,p.xref))
            a,b,c,d=self.shape(i,"Rect",w,h)
            t,value=self.val(i,"Contents")
            require(t=="string" and 1<=len(value)<=MAX_TEXT,
                    "A plain Text note is missing readable text or exceeds 480 characters.")
            value=value.replace("\r\n","\n").replace("\r","\n").strip()
            require(bool(value) and all(ch=="\n" or not unicodedata.category(ch).startswith("C") for ch in value),
                    "Use printable plain note text without formatting controls.")
            for key in keys.intersection({"NM","T","Subj","CreationDate","M"}):
                t,v=self.val(i,key);require(t=="string" and len(v)<=480)
            for key,types in {"C":{"array"},"F":{"int"},"Open":{"bool"},"CA":{"int","float"},"Name":{"name"}}.items():
                if key in keys:
                    t,v=self.val(i,key);require(t in types and len(v)<=80)
                    if key=="C":
                        require(bool(re.fullmatch(r"\[\s*"+NUMBER+r"(?:\s+"+NUMBER+r"){0,3}\s*\]",v)))
                    if key=="Name":require(bool(SAFE_NAME.fullmatch(v)))
            popup=self.ref(i,"Popup",True)
            if popup is not None:
                require(popup in popups)
                popups.remove(popup)
                self.keys(popup,{"Type","Subtype","Parent","Rect","P","Open","F"},{"Subtype","Parent","Rect"})
                require(self.val(popup,"Type") in {("null","null"),("name","/Annot")}
                        and self.ref(popup,"Parent")==i and self.ref(popup,"P",True) in (None,p.xref))
                self.shape(popup,"Rect",w,h)
                for name,kind in (("Open","bool"),("F","int")):
                    require(self.val(popup,name)[0] in ("null",kind))
            if "AP" in keys:
                t,v=self.val(i,"AP")
                m=re.fullmatch(r"<<\s*/N\s*"+REF.pattern+r"\s*>>",v) if t=="dict" else None
                require(m is not None)
                self.stream(int(m[1]),appearance=True)
            result.append({"text":value,"x_mm":round((a+c)/(2*MM),3),"y_mm":round((h-(b+d)/2)/MM,3)})
        require(not popups)
        require(all(i in self.used or self.d.xref_object(i).strip() in ("","null")
                    for i in range(1,self.d.xref_length())))
        return result


def compare_notes(source,annotated):
    require(0<len(annotated)<=MAX_PDF and annotated.startswith(b"%PDF-1."),
            "Choose the annotated Redline-ready A101 PDF (up to 2 MiB).")
    try:
        with fitz.open(stream=source,filetype="pdf") as base,fitz.open(stream=annotated,filetype="pdf") as incoming:
            require(not incoming.is_encrypted and len(incoming)==1 and not incoming.is_repaired,
                    "Use one readable page from the Redline-ready A101.")
            page=incoming[0]
            walk=Walk(incoming)
            walk.base(page)
            notes=walk.notes(page)
            require(proof(page)==proof(base[0]),
                    "The sheet no longer matches this exact Redline-ready A101 source. Export a fresh copy from the selected revision.")
            return notes
    except RedlineError:
        raise
    except (RuntimeError,ValueError,TypeError,IndexError,OverflowError) as exc:
        raise RedlineError("The annotation PDF could not be read reliably.") from exc
