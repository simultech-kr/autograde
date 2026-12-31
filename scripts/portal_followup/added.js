 if (own.added.length) {
   heading('새로 포함한 파일');
   const added = node('ul');
   for (const path of own.added) added.append(node('li',node('code',path)));
   by('body').append(added);
   heading('내용을 변경한 파일');
 }
