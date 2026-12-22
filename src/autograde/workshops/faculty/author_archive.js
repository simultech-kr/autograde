// Student handouts never depend on the instructor ZIP. Reuse the CRC check when reopening drafts.
const {assignmentArchive,singleZip,archiveCRC32}=(()=>{
  const utf8=new TextEncoder();
  const crcTable=new Uint32Array(256);
  for(let i=0;i<256;i++){
    let n=i;
    for(let b=0;b<8;b++) n=(n>>>1)^((n&1)?0xedb88320:0);
    crcTable[i]=n;
  }
  function crc32(bytes){
    let crc=0xffffffff;
    for(let i=0;i<bytes.length;i++) crc=(crc>>>8)^crcTable[(crc^bytes[i])&255];
    return (crc^0xffffffff)>>>0;
  }

  // Fixed-name ZIP32 entries. No timestamps, account metadata, absolute paths or descriptors.
  function pack(files){
    let dataSize=0, indexSize=0;
    const entries=files.map(([name,source,compressed])=>{
      const path=utf8.encode(name);
      const bytes=typeof source==="string"?utf8.encode(source):source;
      const payload=compressed??bytes;
      const offset=dataSize;
      dataSize+=30+path.length+payload.length;
      indexSize+=46+path.length;
      return {offset,path,bytes,payload,method:compressed?8:0};
    });
    const out=new Uint8Array(dataSize+indexSize+22);
    const view=new DataView(out.buffer);
    const u16=(pos,num)=>view.setUint16(pos,num,true);
    const u32=(pos,num)=>view.setUint32(pos,num,true);
    let central=dataSize;
    for(const {offset,path,bytes,payload,method} of entries){
      u32(offset,0x04034b50);
      u32(central,0x02014b50);
      u16(central+4,0x0314);
      const crc=crc32(bytes);
      for(const p of [offset+4,central+6]){
        u16(p,20); u16(p+2,0x800); u16(p+4,method);
        u16(p+8,33); // DOS epoch, 1980-01-01
        u32(p+10,crc); u32(p+14,payload.length); u32(p+18,bytes.length);
        u16(p+22,path.length);
      }
      out.set(path,offset+30);
      out.set(payload,offset+30+path.length);
      u32(central+38,0o100600<<16);
      u32(central+42,offset);
      out.set(path,central+46);
      central+=46+path.length;
    }
    u32(central,0x06054b50);
    u16(central+8,entries.length); u16(central+10,entries.length);
    u32(central+12,indexSize); u32(central+16,dataSize);
    return out;
  }

  // Optional raw DEFLATE of the same bytes, e.g. from CompressionStream("deflate-raw").
  function singleZip(name,bytes,compressed){
    const valid=part=>part instanceof Uint8Array && part.length>0 && part.length<=24*1024*1024;
    if(name!=="Autograde-Python-Lab.html" || !valid(bytes) || (compressed!=null && !valid(compressed))){
      throw new Error("학생용 실습 파일의 이름과 크기를 확인하세요.");
    }
    return pack([[name,bytes,compressed]]);
  }

  // Match assignment_documents.student_readme. Never include grading-only output, hints or evaluation.
  function readme(task,tests){
    const practice=tests.filter(t=>t.public===true && t.practice===true);
    let page=task+"\n";
    if(!practice.length) return page;
    page+="\n## 제출 전 연습 예제\n\n학습 홈에서 로컬 연습을 열고 예제를 선택해 `main.py`를 실행하세요. 연습 결과는 점수에 반영되지 않습니다. 과제를 마치면 공식 제출하세요.\n";
    function block(text){
      if(!text) return "없음 (빈 문자열)";
      const fence="~".repeat(Math.max(3,...(text.match(/~+/g)||[]).map(m=>m.length+1)));
      const lf=text.endsWith("\n");
      return fence+"text\n"+text+(lf?"":"\n")+fence+"\n\n마지막 줄바꿈 "+(lf?"있음":"없음");
    }
    practice.forEach((t,i)=>{
      const title=t.title.trim().replace(/\s+/gu," ").replace(/[^\p{L}\p{N}\s]/gu,"\\$&");
      page+="\n### 예제 "+(i+1)+" · "+title+"\n\n입력\n\n"+block(t.input)+"\n\n예상 출력\n\n"+block(t.output)+"\n";
    });
    return page;
  }

  function assignmentArchive(lesson,negativeScore){
    const fail=()=>{throw new Error("과제의 설명, 코드, 배점과 공개 예제를 확인한 뒤 다시 저장하세요.");};
    function text(value,max){
      if(typeof value!=="string" || value.length>max || /[\0\uD800-\uDFFF]/u.test(value)) fail();
      return value;
    }
    const title=text(lesson.title,200), task=text(lesson.task,20000);
    const {starter,solution,negative}=lesson;
    for(const [code,max] of [[starter,512*1024],[solution,1048576],[negative,1048576]]){
      if(!text(code,max).trim() || utf8.encode(code).length>max) fail();
    }
    if(!title.trim() || starter.trim()===solution.trim() || negative.trim()===solution.trim() ||
       !Array.isArray(lesson.tests) || !lesson.tests.length || lesson.tests.length>50) fail();
    let total=0, practices=0;
    const tests=lesson.tests.map(t=>{
      if(!Number.isFinite(t.weight) || t.weight<=0 || t.weight>10000 || typeof t.public!=="boolean") fail();
      const item={title:text(t.title,200),input:text(t.input,1048576),output:text(t.output,1048576),
                  weight:t.weight,public:t.public};
      if(t.practice!==undefined){
        if(typeof t.practice!=="boolean") fail();
        item.practice=t.practice;
        if(t.practice){
          if(!t.public || ++practices>5 || [item.title,item.input,item.output].some(v=>v.includes("\r") || utf8.encode(v).length>4096)) fail();
        }
      }
      for(const k of ["hint","evaluation"]) if(t[k]!==undefined) item[k]=text(t[k],2048);
      total+=t.weight;
      return item;
    });
    if(!Number.isFinite(negativeScore) || negativeScore<0 || negativeScore>=total) fail();

    // The importer's strict JSON comparison distinguishes 60 from 60.0. Only trusted
    // numeric fields use this encoder. User text always passes through JSON.stringify.
    const decimal=n=>Number.isInteger(n)?String(n)+".0":String(n);
    const rows=tests.map(({weight,...fields})=>'{"weight":'+decimal(weight)+','+JSON.stringify(fields).slice(1));
    const grading='{"negative_score":'+decimal(negativeScore)+',"tests":['+rows.join(",")+']}';
    // Server JSON adds a space after separators and float exponent padding.
    if(utf8.encode(grading).length+tests.length*20>1024*1024) fail();
    const document=JSON.stringify({title,description:task,language:"python",mode:"direct",platform:"linux",
      opens_at:null,due_at:null,result_policy:"immediate",tests,negative_score:negativeScore});
    return pack([
      ["document.json",document],
      ["download-info.json",JSON.stringify({origin:"web",draft_id:"draft_python_classroom",assignment_id:null,unavailable:{}})],
      ["starter.zip",pack([["main.py",starter],["README.md",readme(task,tests)]])],
      ["solution.zip",pack([["main.py",solution]])],
      ["negative.zip",pack([["main.py",negative]])],
      ["grading.zip",pack([["tests.json",grading],["solution/main.py",solution],["negative/main.py",negative]])]
    ]);
  }
  return {assignmentArchive,singleZip,archiveCRC32:crc32};
})();
