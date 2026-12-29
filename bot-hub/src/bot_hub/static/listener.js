'use strict';
// Host bindings for the Listener origin. CSRF stays in this page.
const $ = id => document.getElementById(id);
const state = {}, overview = {bots:[],management:{},listenerHost:true};
let csrf;
class Unauthorized extends Error {}
function el(tag,attrs,...children) {
  const node=document.createElement(tag);
  for (const [key,value] of Object.entries(attrs || {})) if (value!=null && value!==false) node.setAttribute(key,value);
  for (const child of children.flat()) if (child!=null && child!==false) node.append(child);
  return node;
}
function when(ms) {
  return new Date(ms).toLocaleString('vi-VN',{timeZone:'Asia/Ho_Chi_Minh',hour:'2-digit',minute:'2-digit',day:'2-digit',month:'2-digit'});
}
function showLogin() { location.assign('/'); }
function showToast(message) { $('toast').textContent=message; }
function askConfirm(title,body,label,danger,action) {
  const dialog=$('confirm-dialog');
  $('confirm-title').textContent=title;
  $('confirm-text').textContent=body;
  $('confirm-ok').textContent=label;
  $('cancel').onclick=()=>dialog.close();
  $('confirm-ok').onclick=()=>{dialog.close();action();};
  dialog.showModal();
}
async function apiJson(path,options={}) {
  const headers=options.method ? {'Content-Type':'application/json','X-CSRF-Token':csrf} : {};
  const response=await fetch(path.replace('/api/ai/','/bot-ai/'),{...options,headers,cache:'no-store'});
  if (response.status===401) throw new Unauthorized();
  const data=await response.json();
  if (!response.ok) throw Object.assign(new Error(data.error),{status:response.status});
  if (data.csrf) csrf=data.csrf;
  return data;
}
function loadAdminTab() {
  state.admin=new URLSearchParams(location.hash.slice(1)).get('admin')==='costs'?'costs':'ai';
  $('page-title').textContent=state.admin==='costs'?'Chi phí':'AI & Provider';
  BotAI.load();
}
document.documentElement.dataset.theme=localStorage.getItem('listener-admin.theme') || 'light';
$('reload').onclick=loadAdminTab;
window.addEventListener('hashchange',loadAdminTab);
loadAdminTab();