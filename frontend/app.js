const API = "";
let token = localStorage.getItem("bs_token") || "";
let me = null;
let currentAuth = "signup";

function headers(json=true){
  const h = {};
  if(json) h["Content-Type"] = "application/json";
  if(token) h["Authorization"] = "Bearer " + token;
  return h;
}
async function api(path, options={}){
  const res = await fetch(API + path, {...options, headers:{...headers(), ...(options.headers||{})}});
  const data = await res.json().catch(()=>({detail:"Unexpected server response"}));
  if(!res.ok) throw new Error(data.detail || "Something went wrong.");
  return data;
}
function toast(msg){
  const el=document.getElementById("toast"); el.textContent=msg; el.style.display="block";
  clearTimeout(window.toastTimer); window.toastTimer=setTimeout(()=>el.style.display="none",2800);
}
function showAuth(mode){
  currentAuth=mode;
  document.getElementById("welcomeView").classList.add("hidden");
  document.getElementById("appView").classList.add("hidden");
  document.getElementById("authView").classList.remove("hidden");
  const signup=mode==="signup";
  document.getElementById("nameLabel").classList.toggle("hidden",!signup);
  document.getElementById("nameInput").required=signup;
  document.getElementById("authTitle").innerHTML=signup?'Exchange Skills,<br><span>Grow Together.</span>':'Welcome back!';
  document.getElementById("formTitle").textContent=signup?"Create your account":"Log in to BlueSkill";
  document.getElementById("authSubmit").textContent=signup?"Create account":"Log in";
  document.getElementById("authSwitch").innerHTML=signup?'Already a member? <a href="#" onclick="showAuth(\\'login\\');return false;">Log in</a>':'New to BlueSkill? <a href="#" onclick="showAuth(\\'signup\\');return false;">Create an account</a>';
}
function showPage(name){
  if(!token){showAuth("login");return;}
  document.getElementById("authView").classList.add("hidden");
  document.getElementById("welcomeView").classList.add("hidden");
  document.getElementById("appView").classList.remove("hidden");
  document.querySelectorAll(".page").forEach(p=>p.classList.add("hidden"));
  document.getElementById("page-"+name).classList.remove("hidden");
  document.querySelectorAll(".nav button").forEach(b=>b.classList.toggle("active",b.textContent.toLowerCase().includes(name==="requests"?"swap requests":name==="swaps"?"my swaps":name)));
  document.getElementById("nav").classList.remove("open");
  if(name==="browse")loadSkills();
  if(name==="home")loadHomeSkills();
  if(name==="requests")loadRequests();
  if(name==="swaps")loadSessions();
  if(name==="profile")loadProfile();
}
document.getElementById("authForm").addEventListener("submit",async e=>{
  e.preventDefault(); const msg=document.getElementById("authMessage"); msg.textContent="Please wait...";
  const body={email:document.getElementById("emailInput").value,password:document.getElementById("passwordInput").value};
  if(currentAuth==="signup")body.name=document.getElementById("nameInput").value;
  try{
    const data=await api(currentAuth==="signup"?"/api/auth/signup":"/api/auth/login",{method:"POST",body:JSON.stringify(body)});
    token=data.token; localStorage.setItem("bs_token",token); me=data.user;
    await refreshMe(); document.getElementById("authView").classList.add("hidden");
    document.getElementById("authActions").innerHTML='<button class="btn ghost" onclick="logout()">Log out</button>';
    showPage("home"); toast(data.message);
  }catch(err){msg.textContent=err.message;}
});
async function refreshMe(){me=await api("/api/me");}
async function logout(){
  try{await api("/api/auth/logout",{method:"POST"});}catch(e){}
  token="";me=null;localStorage.removeItem("bs_token");
  document.getElementById("appView").classList.add("hidden");
  document.getElementById("authActions").innerHTML='<button class="btn ghost" onclick="showAuth(\\'login\\')">Log In</button><button class="btn blue" onclick="showAuth(\\'signup\\')">Sign Up</button>';
  document.getElementById("welcomeView").classList.remove("hidden");toast("Logged out.");
}
function esc(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function skillCard(s){
 return `<article class="skill-card"><div class="card-body"><span class="category">${esc(s.category)}</span><h3>${esc(s.title)}</h3><p>${esc(s.description||"Share knowledge and learn together.")}</p><div class="card-meta"><span>👤 ${esc(s.owner_name||"BlueSkill member")}</span><button class="btn blue" onclick="requestSwap('${s.owner_id}','${esc(s.title)}')">Request Swap</button></div></div></article>`;
}
async function loadSkills(){
 try{
  const q=encodeURIComponent(document.getElementById("skillSearch")?.value||"");
  const cat=encodeURIComponent(document.getElementById("categoryFilter")?.value||"");
  const data=await api(`/api/skills?q=${q}&category=${cat}`);
  document.getElementById("skillsGrid").innerHTML=data.length?data.map(skillCard).join(""):'<div class="empty">No skills found yet. Be the first to publish one!</div>';
 }catch(e){toast(e.message);}
}
async function loadHomeSkills(){
 try{const data=await api("/api/skills");document.getElementById("homeSkills").innerHTML=data.slice(0,3).map(skillCard).join("")||'<div class="empty">No skills yet. Add the first one from your profile.</div>';}catch(e){}
}
async function requestSwap(ownerId,skillTitle){
 if(!ownerId||ownerId===me.id){toast("You cannot request a swap with yourself.");return;}
 const offered=prompt("What skill can you teach in exchange?");
 if(!offered)return;
 const message=prompt("Add a message (optional):")||"";
 try{await api("/api/swaps",{method:"POST",body:JSON.stringify({to_user:ownerId,offered_skill:offered,wanted_skill:skillTitle,message})});toast("Swap request sent!");}catch(e){toast(e.message);}
}
async function loadRequests(){
 try{
  const data=await api("/api/swaps");
  document.getElementById("requestsList").innerHTML=data.length?data.map(s=>{
   const incoming=s.to_user===me.id;
   return `<article class="request-card"><div><h3>${esc(incoming?s.from_name:s.to_name)}</h3><p>${incoming?"Wants to swap with you":"You requested a swap"} · ${esc(s.offered_skill)} ⇄ ${esc(s.wanted_skill)}</p><span class="status ${s.status}">${esc(s.status)}</span>${s.message?`<p>${esc(s.message)}</p>`:""}</div><div class="request-actions">${incoming&&s.status==="pending"?`<button class="btn green" onclick="respondSwap('${s.id}','accepted')">Accept</button><button class="btn ghost" onclick="respondSwap('${s.id}','declined')">Decline</button>`:""}${s.status==="accepted"?`<button class="btn blue" onclick="scheduleSwap('${s.id}','${esc(s.offered_skill)}')">Schedule session</button>`:""}</div></article>`;
  }).join(""):'<div class="empty">No swap requests yet. Browse skills to connect with someone!</div>';
 }catch(e){toast(e.message);}
}
async function respondSwap(id,status){try{await api(`/api/swaps/${id}`,{method:"PATCH",body:JSON.stringify({status})});toast("Request "+status+".");loadRequests();}catch(e){toast(e.message);}}
async function scheduleSwap(id,skill){
 const date=prompt("Enter date and time with timezone, e.g. 2026-12-20T18:00:00+05:30");
 if(!date)return;
 const teacher=prompt("Enter the teacher's user ID (copy it from the API /api/users response or ask your swap partner):");
 if(!teacher)return;
 try{
  const data=await api(`/api/swaps/${id}/sessions`,{method:"POST",body:JSON.stringify({skill,scheduled_at:date,duration_minutes:60,teacher_id:teacher})});
  toast("Session scheduled!");alert("Your Jitsi room: "+data.meeting_url);loadSessions();
 }catch(e){toast(e.message);}
}
async function loadSessions(){
 try{
  const data=await api("/api/sessions");
  document.getElementById("sessionsList").innerHTML=data.length?data.map(s=>`<article class="session-card"><span class="category">${esc(s.status)}</span><h3>${esc(s.skill)}</h3><p>${new Date(s.scheduled_at).toLocaleString()}</p><p>Teacher: ${esc(s.teacher_name)} · Learner: ${esc(s.learner_name)}</p><button class="btn green" onclick="joinSession('${esc(s.room)}')">Join live session</button></article>`).join(""):'<div class="empty">Your scheduled exchanges will appear here.</div>';
 }catch(e){toast(e.message);}
}
function joinSession(room){
 const url="https://meet.jit.si/"+encodeURIComponent(room);
 document.getElementById("modalContent").innerHTML=`<h2>Join your BlueSkill session</h2><p>Jitsi Meet will open in a new tab. Allow camera and microphone access when prompted.</p><a class="btn green" target="_blank" rel="noopener" href="${url}">Open Jitsi Meet ↗</a>`;
 document.getElementById("modal").classList.remove("hidden");
}
function closeModal(){document.getElementById("modal").classList.add("hidden");}
async function loadProfile(){
 try{
  const d=await api("/api/me"),p=d.profile||{};
  document.getElementById("profileUsername").value=p.username||"";
  document.getElementById("profileBio").value=p.bio||"";
  document.getElementById("profileTeach").value=p.teach||"";
  document.getElementById("profileLearn").value=p.learn||"";
 }catch(e){toast(e.message);}
}
document.getElementById("profileForm").addEventListener("submit",async e=>{
 e.preventDefault();try{
  await api("/api/profile",{method:"PATCH",body:JSON.stringify({
   username:document.getElementById("profileUsername").value,
   bio:document.getElementById("profileBio").value,
   teach:document.getElementById("profileTeach").value.split(",").map(x=>x.trim()).filter(Boolean),
   learn:document.getElementById("profileLearn").value.split(",").map(x=>x.trim()).filter(Boolean)
  })});document.getElementById("profileMessage").textContent="Profile saved!";
 }catch(err){document.getElementById("profileMessage").textContent=err.message;}
});
document.getElementById("skillForm").addEventListener("submit",async e=>{
 e.preventDefault();try{
  await api("/api/skills",{method:"POST",body:JSON.stringify({
   title:document.getElementById("newSkillTitle").value,
   category:document.getElementById("newSkillCategory").value,
   description:document.getElementById("newSkillDescription").value
  })});document.getElementById("skillMessage").textContent="Skill published!";
  e.target.reset();loadHomeSkills();
 }catch(err){document.getElementById("skillMessage").textContent=err.message;}
});
async function boot(){
 if(token){
  try{await refreshMe();document.getElementById("authActions").innerHTML='<button class="btn ghost" onclick="logout()">Log out</button>';showPage("home");return;}
  catch(e){token="";localStorage.removeItem("bs_token");}
 }
 document.getElementById("welcomeView").classList.remove("hidden");
}
boot();
