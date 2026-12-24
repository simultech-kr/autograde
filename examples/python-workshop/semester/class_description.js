function instructions() {
  $("title").textContent = lesson.title;
  $("lead").textContent = plain(lesson.task.split(/\n\s*\n/,1)[0]);
  const target = $("task").querySelector("article");
  target.replaceChildren();
  let block=null;
  for(const line of lesson.task.split("\n")){
    if(line.startsWith("\x60\x60\x60")){
      if(block) block=null;
      else {block=element("pre"); target.append(block);}
    }else if(block) block.append(line+"\n");
    else if(line.startsWith("#")) target.append(element("h3",plain(line.replace(/^#+\s*/,""))));
    else if(line.trim()) target.append(element("p",plain(line)));
  }
}
