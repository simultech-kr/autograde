
function accountChecks(report,profile){
 const checks=report.account_checks;
 return report.release===document.querySelector('header span').textContent
  &&report.edition===profile.edition&&report.target==='ubuntu-'+profile.cpu
  &&report.ok===true&&report.synthetic===true&&report.loopback===true
  &&report.external_google_account_tested===false&&report.production_approved===false
  &&report.mfa_login===true&&checks?.faculty_history_denied===403
  &&checks.admin?.grant_from_backup===true&&checks.admin.local_time_verified===true
  &&Array.isArray(checks.starts)&&checks.starts.length===2
  &&checks.starts.every(start=>{
   const c=start.cookie;
   return start.release===report.release&&start.wheel_sha256===report.wheel_sha256
    &&start.installed_sources_matched===true&&c?.path==='/instructor/login'
    &&c.split===true&&c.secure===true&&c.http_only===true&&c.strict===true;
  });
}

const help=by('help'),filter=by('help-filter');
const issues=Array.from(by('issues').querySelectorAll('details'));
function filterCodes(){
 const query=filter.value.trim().toLowerCase();
 const matches=issues.filter(row=>{
  row.hidden=!row.querySelector('code').textContent.includes(query);
  row.open=false;
  return !row.hidden;
 });
 if(matches.length===1||query){
  for(const row of matches){
   row.open=matches.length===1||row.querySelector('code').textContent===query;
  }
 }
 by('help-count').textContent=matches.length?'오류 코드 '+matches.length+'개':
  '일치하는 코드가 없습니다. 철자를 확인하거나 입력을 지워 전체 목록을 보세요.';
 by('issues').scrollTop=0;
}
filter.addEventListener('input',filterCodes);
by('help-open').addEventListener('click',()=>{
 filter.value='';
 filterCodes();
 help.showModal();
});
by('help-close').addEventListener('click',()=>help.close());
help.addEventListener('close',()=>{filter.value='';});
window.addEventListener('pagehide',()=>help.close());
