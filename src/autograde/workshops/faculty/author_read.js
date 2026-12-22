// Local copies only. Nothing is extracted, executed or published by this reader.
// Read the six-member web transfer format checked by assignment_admin._assignment_export.
async function readAssignmentArchive(bytes){
  "use strict";
  const MiB=1024*1024;
  const utf8=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}), encoder=new TextEncoder();
  class ArchiveError extends Error {}
  const damaged="과제 ZIP이 손상되었거나 지원하지 않는 형식입니다. ‘등록 자료 전체’ ZIP을 다시 내려받으세요.";
  function check(ok,message=damaged){ if(!ok) throw new ArchiveError(message); }
  const same=(a,b)=>a.length===b.length && a.every((n,i)=>n===b[i]);

  async function inflate(payload,size){
    check(typeof DecompressionStream==="function","압축 과제는 최신 Chrome에서 열어 주세요.");
    // Bound the input to each decompression step as well as the actual output.
    let cursor=0, used=0;
    const input=new ReadableStream({pull(controller){
      if(cursor===payload.length) return controller.close();
      const end=Math.min(cursor+4096,payload.length);
      controller.enqueue(payload.subarray(cursor,end));
      cursor=end;
    }});
    const reader=input.pipeThrough(new DecompressionStream("deflate-raw")).getReader();
    const result=new Uint8Array(size);
    while(true){
      const {done,value}=await reader.read();
      if(done) break;
      if(used+value.length>size){ await reader.cancel(); throw new ArchiveError(damaged); }
      result.set(value,used);
      used+=value.length;
    }
    check(used===size);
    return result;
  }

  // ZIP32 only. Verify both headers and the complete layout before decoding any member.
  async function members(data,limits,role=false){
    const view=new DataView(data.buffer,data.byteOffset,data.length);
    const u16=i=>view.getUint16(i,true), u32=i=>view.getUint32(i,true);
    const end=data.length-22;
    check(end>=0 && u32(end)===0x06054b50 && u32(end+4)===0 && !u16(end+20));
    const count=u16(end+10), index=u32(end+16);
    check(index+u32(end+12)===end && u16(end+8)===count);
    check(count>0 && (role?count<=128:count===Object.keys(limits).length),
          "과제 구성 파일이 맞지 않습니다. Python 직접 작성 과제의 ‘등록 자료 전체’ ZIP을 선택하세요.");
    let p=index, expanded=0;
    const entries=[], names=new Set(), fileNames=new Set(), files=Object.create(null);
    for(let n=0;n<count;n++){
      check(p+46<=end && u32(p)===0x02014b50 && !u16(p+34));
      const flags=u16(p+8), method=u16(p+10), crc=u32(p+16);
      const packed=u32(p+20), size=u32(p+24), length=u16(p+28), extra=u16(p+30);
      const attributes=u32(p+38), offset=u32(p+42), kind=attributes>>>28;
      check((method===0 || method===8) && !(flags & ~(method===8?0x806:0x800)));
      check(length && length<=1024 && p+46+length<=end);
      const rawName=data.subarray(p+46,p+46+length);
      check((flags & 0x800) || rawName.every(v=>v<128));
      const name=utf8.decode(rawName), dir=name.endsWith("/");
      const path=dir?name.slice(0,-1):name;
      const key=path.normalize("NFC").toLowerCase();
      const reserved=/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)/i;
      check(!/[\\:<>"|?*\x00-\x1f\x7f\ufeff]/u.test(path) &&
            path.split("/").every(part=>part && !/[. ]$/.test(part) && !reserved.test(part)) && !names.has(key));
      names.add(key);
      if(!dir) fileNames.add(key);
      check(!(attributes & 0x400) && (dir || !(attributes & 16)) && (!kind || kind===(dir?4:8)));
      if(!Object.hasOwn(limits,name)){
        check(role && (dir || /\.(md|txt)$/i.test(name)),
              "main.py 한 개로 구성한 과제만 열 수 있습니다. 추가 소스와 데이터 파일은 웹에서 관리하세요.");
      }
      expanded+=size;
      check(size<=(dir?0:limits[name]??MiB) && (!role || expanded<=20*MiB),
            "과제 구성 파일이 너무 큽니다. 코드 또는 첨부 자료의 크기를 확인하세요.");
      check(offset+30<=index && u32(offset)===0x04034b50 && u16(offset+6)===flags &&
            u16(offset+8)===method && u32(offset+14)===crc && u32(offset+18)===packed &&
            u32(offset+22)===size && u16(offset+26)===length &&
            same(rawName,data.subarray(offset+30,offset+30+length)));
      const start=offset+30+length+u16(offset+28);
      check(start+packed<=index && (method===8 || packed===size));
      entries.push({offset,start,packed,size,method,name,crc});
      p+=46+length+extra+u16(p+32);
    }
    check(p===end);
    for(const name of names){
      for(let i=name.indexOf("/");i!==-1;i=name.indexOf("/",i+1)) check(!fileNames.has(name.slice(0,i)));
    }
    entries.sort((a,b)=>a.offset-b.offset);
    let next=0;
    for(const entry of entries){
      check(entry.offset===next);
      next=entry.start+entry.packed;
    }
    check(next===index);
    for(const {start,packed,size,method,name,crc} of entries){
      const payload=data.subarray(start,start+packed);
      const decoded=method===8?await inflate(payload,size):payload;
      check(archiveCRC32(decoded)===crc);
      if(Object.hasOwn(limits,name)) files[name]=decoded;
    }
    check(Object.keys(limits).every(name=>Object.hasOwn(files,name)));
    return files;
  }

  // JSON.parse discards duplicate keys. Check escaped key spellings before conversion.
  function json(data){
    const raw=utf8.decode(data), stack=[];
    let count=0, separators=0;
    for(let i=0;i<raw.length;i++){
      const ch=raw[i];
      if(ch===",") check(++separators<=1024);
      else if(ch==="{" || ch==="["){
        check(stack.length<6 && ++count<=128);
        stack.push(new Set());
      }else if(ch==="}" || ch==="]") stack.pop();
      else if(ch==='"'){
        const start=i++;
        for(;i<raw.length && raw[i]!=='"';i++) if(raw[i]==="\\") i++;
        const end=i+1;
        let k=end;
        while(k<raw.length && /\s/.test(raw[k])) k++;
        if(raw[k]===":"){
          const key=JSON.parse(raw.slice(start,end)), fields=stack.at(-1);
          check(fields && fields.size<16 && !fields.has(key),"과제 설정에 중복되거나 잘못된 항목이 있습니다.");
          fields.add(key);
        }
      }
    }
    return JSON.parse(raw);
  }
  function shape(obj,required,optional=[]){
    check(obj && typeof obj==="object" && !Array.isArray(obj) &&
          required.every(k=>Object.hasOwn(obj,k)) &&
          Object.keys(obj).every(k=>required.includes(k) || optional.includes(k)),
          "과제 설정이 누락되었거나 지원하지 않는 항목이 있습니다.");
  }
  const text=(s,limit)=>typeof s==="string" && s.length<=limit && !/[\0\uD800-\uDFFF]/u.test(s);
  function validDate(s){
    return s===null || (typeof s==="string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$/.test(s) &&
      Number.isFinite(Date.parse(s)) && new Date(s).toISOString()===s.slice(0,23)+"Z");
  }
  function validate(doc,config){
    shape(doc,["title","description","language","mode","platform","opens_at","due_at","result_policy","negative_score","tests"]);
    check(doc.language==="python" && doc.mode==="direct" && doc.platform==="linux",
          "Linux용 Python 직접 작성 과제를 선택하세요.");
    check(text(doc.title,200) && doc.title.trim() && text(doc.description,20000));
    const {opens_at,due_at,result_policy,tests,negative_score}=doc;
    check(validDate(opens_at) && validDate(due_at) && (!opens_at || !due_at || opens_at<due_at) &&
          ["immediate","score_only","after_deadline"].includes(result_policy) &&
          (result_policy!=="after_deadline" || due_at),"과제 일정 또는 결과 공개 설정을 확인하세요.");
    shape(config,["tests","negative_score"]);
    const mismatch="과제와 채점 자료가 일치하지 않습니다. 같은 버전의 ZIP을 선택하세요.";
    check(Array.isArray(tests) && tests.length>=1 && tests.length<=50 &&
          encoder.encode(JSON.stringify(tests)).length<=MiB,"테스트는 1~50개, 합계 1 MiB 이하여야 합니다.");
    check(Array.isArray(config.tests) && config.tests.length===tests.length &&
          config.negative_score===negative_score,mismatch);
    let total=0, practice=0;
    tests.forEach((t,i)=>{
      shape(t,["title","input","output","weight","public"],["evaluation","hint","practice"]);
      check(text(t.title,200) && text(t.input,MiB) && text(t.output,MiB) &&
            ["evaluation","hint"].every(k=>!Object.hasOwn(t,k) || text(t[k],2048)) &&
            Number.isFinite(t.weight) && t.weight>0 && t.weight<=10000 && typeof t.public==="boolean" &&
            (!Object.hasOwn(t,"practice") || typeof t.practice==="boolean"),
            "테스트 "+(i+1)+"의 입력·출력, 배점과 공개 설정을 확인하세요.");
      if(t.practice){
        check(t.public && ++practice<=5 && [t.title,t.input,t.output].every(s=>
              !s.includes("\r") && encoder.encode(s).length<=4096),
              "연습 예제는 공개 테스트에서만 최대 5개, 입출력은 각각 4096바이트까지 선택하세요.");
      }
      const other=config.tests[i];
      shape(other,Object.keys(t));
      check(Object.keys(t).every(k=>other[k]===t[k]),mismatch);
      total+=t.weight;
    });
    check(Number.isFinite(negative_score) && negative_score>=0 && negative_score<total,
          "오답 기대 점수는 0 이상, 만점 미만이어야 합니다.");
  }

  try{
    check(bytes instanceof Uint8Array && bytes.length>0 && bytes.length<=25*MiB,
          "25 MiB 이하의 과제 ZIP을 선택하세요.");
    const outer=await members(bytes,{"document.json":2*MiB,"download-info.json":4096,
      "grading.zip":5*MiB,"starter.zip":5*MiB,"solution.zip":5*MiB,"negative.zip":5*MiB});
    const info=json(outer["download-info.json"]);
    shape(info,["assignment_id","draft_id","origin","unavailable"]);
    shape(info.unavailable,[]);
    check(info.origin==="web" && typeof info.draft_id==="string" && /^draft_[a-zA-Z0-9_-]{1,128}$/.test(info.draft_id) &&
          (info.assignment_id===null || (typeof info.assignment_id==="string" && /^[a-zA-Z0-9_-]{1,128}$/.test(info.assignment_id))));
    const doc=json(outer["document.json"]);
    const grade=await members(outer["grading.zip"],{"solution/main.py":MiB,"negative/main.py":MiB,"tests.json":2*MiB});
    validate(doc,json(grade["tests.json"]));
    const codes={};
    for(const role of ["starter","solution","negative"]){
      const source=(await members(outer[role+".zip"],{"main.py":role==="starter"?MiB/2:MiB},true))["main.py"];
      check(role==="starter" || same(source,grade[role+"/main.py"]),"정답 또는 오답 코드가 채점 자료와 다릅니다.");
      const code=utf8.decode(source).replace(/^\ufeff/,"");
      check(code.trim() && !code.includes("\0") && code.length<=24000,
            "학생용·정답·오답 main.py는 각각 UTF-8로 1~24,000자까지 열 수 있습니다.");
      codes[role]=code;
    }
    check(![codes.starter,codes.negative].some(code=>code.trim()===codes.solution.trim()),
          "정답이 학생용 코드 또는 오답과 같습니다. 서로 다른 코드를 사용하세요.");
    const {title,description:task,tests,negative_score,opens_at,due_at,result_policy}=doc;
    return {title,task,...codes,tests,negative_score,opens_at,due_at,result_policy};
  }catch(error){
    if(error instanceof ArchiveError) throw error;
    throw new ArchiveError(damaged);
  }
}
