'use strict';
const tabs=[...document.querySelectorAll('nav a')];
document.querySelector('.skip').addEventListener('click',event=>{
  event.preventDefault();
  document.querySelector('main').focus();
});
function openTab(moveFocus){
  const active=tabs.find(link=>link.hash===location.hash)||tabs[0];
  for(const link of tabs){
    document.getElementById(link.hash.slice(1)).hidden=link!==active;
    if(link===active)link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  }
  if(moveFocus)document.getElementById(active.hash.slice(1)+'-title').focus({preventScroll:true});
  window.scrollTo(0,0);
}
if('scrollRestoration' in history)history.scrollRestoration='manual';
for(const link of tabs)link.addEventListener('click',event=>{
  if(location.hash!==link.hash||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
  event.preventDefault();
  openTab(true);
});
window.addEventListener('hashchange',()=>openTab(true));
window.addEventListener('pageshow',()=>openTab(false));
openTab(false);
