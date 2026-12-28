const el=id=>document.getElementById(id);
const question=el("question"), conversation=el("conversation"), mic=el("mic"), send=el("send"), voiceStatus=el("voice-status");
let busy=false, acquiringMic=false, recording=false, recorder=null, stream=null, supportsServer=false, recognition=null, generation=0, playback=null, recordTimer=null;
const speech=window.SpeechRecognition||window.webkitSpeechRecognition;
let speechGeneration=0, activeReadButton=null, activeAudioUrl=null, browserVoice=null;
let speechPhase="idle", mouthFrame=null, latestAnswer=null;
const mascotDock=el("mascot-dock"), mascotCaption=el("mascot-state"), readToggle=el("speak");
const mascotLabels={quiet:"Quiet mode",ready:"Voice ready",listening:"Listening...",thinking:"Thinking...",preparing:"Preparing voice...",speaking:"Speaking"};
function syncMascot(){
 const state=speechPhase==="speaking"?"speaking":speechPhase==="preparing"?"preparing":
  recording||acquiringMic?"listening":busy?"thinking":readToggle.checked?"ready":"quiet";
 if(mascotDock.dataset.state!==state){
  mascotDock.dataset.state=state;mascotCaption.textContent=mascotLabels[state];
 }
}
function setSpeechPhase(phase){speechPhase=phase;syncMascot()}
function stopMouth(){
 if(mouthFrame!==null){cancelAnimationFrame(mouthFrame);mouthFrame=null}
 delete mascotDock.dataset.envelope;
 mascotDock.style.removeProperty("--mouth-level");mascotDock.style.removeProperty("--speech-energy");
}
// Decode the already generated MP3 offline. No second playback or microphone access is needed.
// Each 40ms volume sample drives the mouth as the original audio plays.
async function voiceEnvelope(metadata){
 if(metadata?.mouthEnvelope)return metadata.mouthEnvelope;
 const OfflineContext=window.OfflineAudioContext||window.webkitOfflineAudioContext;
 if(!OfflineContext||(!metadata?.audio_base64&&!metadata?.speechBlob))return null;
 try{
  const bytes=metadata.speechBlob?await metadata.speechBlob.arrayBuffer():
   Uint8Array.from(atob(metadata.audio_base64),c=>c.charCodeAt(0)).buffer;
  const decoder=new OfflineContext(1,1,44100);
  const buffer=await decoder.decodeAudioData(bytes);
  const samples=buffer.getChannelData(0), windowSize=Math.max(1,Math.round(buffer.sampleRate*.04));
  const values=new Float32Array(Math.ceil(samples.length/windowSize));
  let peak=0;
  for(let i=0;i<values.length;i++){
   let sum=0,n=0;
   const end=Math.min((i+1)*windowSize,samples.length);
   for(let j=i*windowSize;j<end;j+=4){sum+=samples[j]*samples[j];n++}
   values[i]=Math.sqrt(sum/Math.max(1,n));peak=Math.max(peak,values[i]);
  }
  if(peak<.001)return null;
  const envelope={values,peak,step:windowSize/buffer.sampleRate};
  metadata.mouthEnvelope=envelope;
  return envelope;
 }catch{return null}
}
async function trackMouth(audio,metadata,request){
 if(window.matchMedia("(prefers-reduced-motion: reduce)").matches)return;
 const envelope=await voiceEnvelope(metadata);
 if(!envelope||request!==speechGeneration||playback!==audio)return;
 mascotDock.dataset.envelope="true";
 let smooth=0;
 const frame=()=>{
  if(request!==speechGeneration||playback!==audio)return;
  const index=Math.max(0,Math.floor((audio.currentTime||0)/envelope.step));
  const energy=audio.paused||audio.ended||speechPhase!=="speaking"?0:
   Math.min(1,(envelope.values[index]||0)/(envelope.peak*.7));
  smooth=smooth*.30+energy*.70;
  mascotDock.style.setProperty("--mouth-level",(.13+smooth*.87).toFixed(3));
  mascotDock.style.setProperty("--speech-energy",smooth.toFixed(3));
  mouthFrame=requestAnimationFrame(frame);
 };
 mouthFrame=requestAnimationFrame(frame);
}

const DEMO_EMPLOYEE="E101";
let conversationId=crypto.randomUUID();
let activeHistoryId=null;
let policyRequest=0;
const historyList=el("history-list");
async function refreshHistory(){
 try{
  const res=await fetch("/api/conversations");if(!res.ok)throw Error("History unavailable");
  const rows=await res.json();historyList.replaceChildren();
  for(const row of rows){
   const button=document.createElement("button");button.type="button";button.className="history-item";
   button.dataset.conversationId=row.id;button.title=row.title;
   button.classList.toggle("active",row.id===activeHistoryId);
   if(row.id===activeHistoryId)button.setAttribute("aria-current","page");
   const icon=document.createElementNS("http://www.w3.org/2000/svg","svg");
   icon.setAttribute("class","icon");const use=document.createElementNS("http://www.w3.org/2000/svg","use");use.setAttribute("href","#chat");icon.append(use);
   const title=document.createElement("span");title.textContent=row.title;button.append(icon,title);historyList.append(button);
  }
  if(!rows.length){const note=document.createElement("p");note.className="history-empty";note.textContent="Your conversations will appear here.";historyList.append(note)}
  lockControls();
 }catch{
  const note=document.createElement("p");note.className="history-empty";note.textContent="History unavailable. Try again after refreshing.";historyList.replaceChildren(note);
 }
}
async function saveIndicator(data){
 if(data.history_saved===true){activeHistoryId=conversationId;await refreshHistory()}
 else if(data.history_saved===false)status("Answer received, but conversation history could not be saved.");
}
async function loadConversation(id){
 if(busy||recording||acquiringMic)return;
 busy=true;lockControls();
 try{
  const response=await fetch("/api/conversations/"+encodeURIComponent(id));
  if(!response.ok)throw Error("History unavailable");
  const data=await response.json();
  clearView();conversationId=data.id;activeHistoryId=data.id;
  el("welcome")?.remove();
  for(const turn of data.turns){addMessage(turn.question,"user");addMessage(turn.response.answer,"assistant",turn.response)}
  await refreshHistory();
  status("Saved conversation opened.");
  document.querySelector(".sidebar").classList.remove("history-open");el("history-toggle").setAttribute("aria-expanded","false");
 }catch{status("Unable to open the saved conversation.")}
 finally{busy=false;lockControls();question.focus()}
}
async function openPolicy(documentName,section){
 if(!["hr.md","it.md"].includes(documentName))return;
 const dialog=el("policy-dialog"),content=el("policy-content"),request=++policyRequest;
 el("policy-title").textContent=documentName==="hr.md"?"HR employee handbook":"IT service handbook";
 content.textContent="Loading policy...";
 if(!dialog.open)dialog.showModal();
 try{
  const response=await fetch("/api/policies/"+encodeURIComponent(documentName));
  if(!response.ok)throw Error("Policy unavailable");
  const raw=await response.text();if(request!==policyRequest||!dialog.open)return;
  const lines=raw.split(/\r?\n/);content.replaceChildren();
  const note=document.createElement("p");note.className="policy-heading-note";note.textContent=section?"Referenced policy section is highlighted below.":"Company policy and employee guidance.";content.append(note);
  let current=null,paragraph=null,highlight=null;
  for(const line of lines){
   if(line.startsWith("# "))continue;
   if(line.startsWith("## ")){
    current=document.createElement("section");current.className="policy-section";
    const heading=document.createElement("h3");heading.textContent=line.slice(3).trim();paragraph=document.createElement("p");
    current.append(heading,paragraph);content.append(current);
    if(section&&heading.textContent.toLowerCase()===section.trim().toLowerCase()){current.classList.add("highlighted");highlight=current}
   }else if(paragraph&&line.trim()){paragraph.textContent+=(paragraph.textContent?"\n":"")+line}
  }
  if(!current)throw Error("Policy format unavailable");
  if(section&&!highlight)note.textContent="Policy handbook. Referenced section could not be matched.";
  content.scrollTop=0;
  if(highlight)requestAnimationFrame(()=>{content.scrollTop=highlight.offsetTop-content.offsetTop-12});
 }catch{if(request===policyRequest)content.textContent="The policy is unavailable. Please close and try again."}
}
el("close-policy").addEventListener("click",()=>el("policy-dialog").close());
el("policy-dialog").addEventListener("close",()=>{policyRequest++});

function status(message){voiceStatus.textContent=message}
const welcomeTemplate=el("welcome").cloneNode(true);
const metrics={questions:0,sources:0,tickets:0,synced:0};
function resizeInput(){question.style.height="auto";question.style.height=Math.min(question.scrollHeight,140)+"px"}
function count(key,amount=1){
 metrics[key]+=amount;
 const node=el("metric-"+key);node.textContent=metrics[key];node.classList.remove("bump");void node.offsetWidth;node.classList.add("bump");
}
function activity(title,detail,color="#0c66e4"){
 const list=el("activity-list");list.querySelector(".empty-activity")?.remove();
 const entry=document.createElement("div");entry.className="activity-entry";
 const dot=document.createElement("i");dot.className="activity-dot";dot.style.setProperty("--dot",color);
 const body=document.createElement("div"),label=document.createElement("strong"),note=document.createElement("small");
 label.textContent=title;note.textContent=detail;body.append(label,note);entry.append(dot,body);list.prepend(entry);
 while(list.children.length>5)list.lastElementChild.remove();
}
function trackResponse(data){
 const policies=(data.sources||[]).filter(src=>src.type==="policy");
 if(policies.length){count("sources",policies.length);activity("Policy references found",policies.length+" source(s) retrieved","#169875")}
 if(data.ticket?.ticket_id){
  count("tickets");activity("Ticket created",data.ticket.ticket_id,"#a54800");
  if(data.ticket.monday?.status==="created"){count("synced");activity("monday.com synced","Item "+data.ticket.monday.item_id,"#006b73")}
  else activity("monday.com not confirmed","Local ticket saved","#a54800");
 }else if(data.status!=="answered"){
  activity("Request "+data.status.replaceAll("_"," "), "Agent response", "#a54800");
 }else if(!policies.length){
  const mcp=(data.sources||[]).some(src=>src.type==="mcp");
  activity(mcp?"Employee lookup completed":"Answer received",mcp?"MCP response":"Clerix response","#0c66e4");
 }
}
function lockControls(){
 const locked=busy||recording||acquiringMic;
 send.disabled=locked;question.disabled=locked;
 mic.disabled=busy||acquiringMic;el("new-chat").disabled=locked;
 document.querySelectorAll("[data-question],[data-draft],#hero-voice,[data-conversation-id]").forEach(b=>b.disabled=locked);
 syncMascot();
}
function clearView(){
 generation++;latestAnswer=null;stopSpeech();conversation.replaceChildren(welcomeTemplate.cloneNode(true));question.value="";resizeInput();
 for(const key in metrics){metrics[key]=0;el("metric-"+key).textContent="0"}
 const empty=document.createElement("p");empty.className="empty-activity";empty.textContent="Start a conversation to see your activity here.";el("activity-list").replaceChildren(empty);
 conversation.scrollTop=0;
}
function resetConversation(){
 if(busy||recording||acquiringMic)return;
 clearView();conversationId=crypto.randomUUID();activeHistoryId=null;
 refreshHistory();question.focus();
}

question.addEventListener("input",resizeInput);

function addMessage(text, type, metadata){
 const item=document.createElement("div"); item.className="message "+type;item.dataset.state=metadata?.status||type;
 if(type==="assistant"){const icon=document.createElement("div");icon.className="agent-icon";icon.textContent="C";item.append(icon)}
 const bubble=document.createElement("div");bubble.className="bubble";
 if(metadata&&metadata.status!=="answered"&&metadata.status!=="processing"){const label=document.createElement("div");label.className="status";label.textContent=metadata.status.replaceAll("_"," ");bubble.append(label)}
 const content=document.createElement("div");content.textContent=text;bubble.append(content);
 if(type==="user")count("questions");
 if(metadata?.status==="processing"){
  const dots=document.createElement("span");dots.className="typing-dots";dots.setAttribute("aria-hidden","true");
  for(let i=0;i<3;i++)dots.append(document.createElement("i"));content.append(dots);
 }
 if(metadata?.ticket?.ticket_id){
  const actions=document.createElement("div");actions.className="ticket-actions";
  const button=document.createElement("button");button.type="button";button.className="ticket-button";button.textContent="Open ticket";
  button.setAttribute("aria-expanded","false");
  const panel=document.createElement("div");panel.className="ticket-panel";panel.hidden=true;
  const owner=DEMO_EMPLOYEE;
  button.addEventListener("click",async()=>{
   if(!panel.hidden){panel.hidden=true;button.textContent="Open ticket";button.setAttribute("aria-expanded","false");return}
   panel.hidden=false;button.textContent="Close ticket";button.setAttribute("aria-expanded","true");panel.textContent="Loading ticket details...";
   try{
    const response=await fetch("/api/tickets/"+encodeURIComponent(metadata.ticket.ticket_id)+"?employee_id="+encodeURIComponent(owner));
    if(!response.ok)throw Error("Ticket unavailable");
    const data=await response.json();
    panel.replaceChildren();
    for(const [label,value] of [["Ticket ID",data.ticket_id],["Category",data.category],["Status",data.status],["Issue",data.description],["Created",data.created_at],["monday.com item ID",data.monday_item_id]]){
      if(!value)continue;
      const row=document.createElement("div");row.className="ticket-field";
      const key=document.createElement("strong");key.textContent=label;
      const val=document.createElement("span");val.textContent=value;
      row.append(key,val);panel.append(row);
    }
   }catch{panel.textContent="Ticket details are unavailable. Please close and try again."}
  });
  actions.append(button);
  const tag=document.createElement("span");tag.className="sync-tag";
  const remote=metadata.ticket.monday?.status;
  tag.textContent=remote==="created"?"monday.com synced":remote==="not_configured"?"monday.com not configured":"monday.com not confirmed";
  if(remote==="created")tag.classList.add("synced");actions.append(tag);bubble.append(actions,panel);
 }
 const policies=(metadata?.sources||[]).filter(source=>source.type==="policy");
 if(policies.length){
  const details=document.createElement("details");details.className="source-details";
  const summary=document.createElement("summary");summary.textContent=policies.length===1?"View policy source":"View policy sources";details.append(summary);
  const refs=document.createElement("div");refs.className="sources";
  for(const source of policies){
   const link=document.createElement("a");link.className="source";
   const handbook=source.document==="hr.md"?"HR handbook":"IT handbook";
   link.textContent=handbook+" - "+source.section;
   link.href="/api/policies/"+encodeURIComponent(source.document);link.dataset.policy=source.document;link.dataset.section=source.section;
   refs.append(link);
  }
  details.append(refs);bubble.append(details);
 }

 if(type==="assistant"&&metadata&&metadata.status!=="processing"){
  const actions=document.createElement("div");actions.className="message-actions";
  const copy=document.createElement("button");copy.type="button";copy.textContent="Copy answer";
  copy.addEventListener("click",async()=>{try{await navigator.clipboard.writeText(text);copy.textContent="Copied!";setTimeout(()=>copy.textContent="Copy answer",1600)}catch{status("Copy unavailable in this browser.")}});
  const read=document.createElement("button");read.type="button";read.textContent="Read aloud";read.dataset.read="true";
  read.addEventListener("click",()=>{if(activeReadButton===read)stopSpeech();else speak(text,metadata,read)});
  actions.append(copy,read);bubble.append(actions);latestAnswer={text,metadata,button:read};trackResponse(metadata);
 }
 item.append(bubble);conversation.append(item);conversation.scrollTop=conversation.scrollHeight;return item;
}
function stopSpeech(){
 speechGeneration++;stopMouth();window.speechSynthesis?.cancel();
 if(playback){playback.pause();playback=null}
 if(activeAudioUrl){URL.revokeObjectURL(activeAudioUrl);activeAudioUrl=null}
 if(activeReadButton){activeReadButton.textContent="Read aloud";activeReadButton=null}
 setSpeechPhase("idle");
}
async function speak(text,metadata,button){
 stopSpeech();
 const request=speechGeneration;activeReadButton=button||null;
 if(button)button.textContent="Preparing voice...";
 setSpeechPhase("preparing");
 try{
  await voiceReady;
  if(request!==speechGeneration)return;
  if(supportsServer||metadata?.speech_token){
   if(metadata?.audio_base64&&metadata.tts_provider==="openai"){
    playback=new Audio("data:audio/mpeg;base64,"+metadata.audio_base64);
   }else{
    if(!metadata?.speech_token)throw Error("Answer not authorized for speech");
    if(!metadata.speechBlob){
     const res=await fetch("/api/speech",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({answer:text,speech_token:metadata.speech_token})});
     if(!res.ok)throw Error("Speech unavailable");
     metadata.speechBlob=await res.blob();
    }
    if(request!==speechGeneration)return;
    activeAudioUrl=URL.createObjectURL(metadata.speechBlob);playback=new Audio(activeAudioUrl);
   }
   const current=playback;
   current.onplaying=()=>{if(request===speechGeneration)setSpeechPhase("speaking")};
   current.onwaiting=()=>{if(request===speechGeneration)setSpeechPhase("preparing")};
   current.onended=()=>{if(request===speechGeneration)stopSpeech()};
   current.onerror=()=>{if(request===speechGeneration){stopSpeech();status("Voice playback unavailable. Try Read aloud again.")}};
   await current.play();
   if(request!==speechGeneration){current.pause();return}
   setSpeechPhase("speaking");trackMouth(current,metadata,request);
   if(button)button.textContent="Stop reading";
  }else{
   if(!window.speechSynthesis)throw Error("Speech unavailable");
   const utterance=new SpeechSynthesisUtterance(text);utterance.lang="en-US";
   if(!browserVoice){const voices=window.speechSynthesis.getVoices();browserVoice=voices.find(v=>v.lang==="en-US"&&v.default)||voices.find(v=>v.lang==="en-US")||null}
   if(browserVoice)utterance.voice=browserVoice;
   utterance.onstart=()=>{if(request===speechGeneration)setSpeechPhase("speaking")};
   utterance.onend=()=>{if(request===speechGeneration)stopSpeech()};
   utterance.onerror=()=>{if(request===speechGeneration){stopSpeech();status("Voice playback unavailable. Try Read aloud again.")}};
   window.speechSynthesis.speak(utterance);
   if(button)button.textContent="Stop reading";
  }
 }catch{if(request===speechGeneration){stopSpeech();status("Voice playback unavailable. Try Read aloud again.")}}
}
async function ask(text,channel="text"){
 text=text.trim();if(!text||busy||recording||acquiringMic)return;
 if(text.length>2000){status("Questions are limited to 2,000 characters.");return}
 stopSpeech();const token=generation;busy=true;lockControls();
 el("welcome")?.remove();addMessage(text,"user");question.value="";resizeInput();const pending=addMessage("Checking your request","assistant",{status:"processing"});activity("Question submitted",channel==="voice"?"Spoken question":"Typed question");
 try{const response=await fetch("/api/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:text,employee_id:DEMO_EMPLOYEE,channel,conversation_id:conversationId})});
  if(!response.ok)throw Error("Request failed");const data=await response.json();if(token!==generation)return;pending.remove();const item=addMessage(data.answer,"assistant",data);if(channel==="voice"||el("speak").checked)speak(data.answer,data,item.querySelector("[data-read]"));await saveIndicator(data);
 }catch{if(token===generation){pending.remove();addMessage("Clerix is unavailable. Please try again.","assistant")}}
 finally{if(token===generation){busy=false;lockControls();question.focus()}}
}
readToggle.addEventListener("change",()=>{
 if(!readToggle.checked)stopSpeech();
 else if(latestAnswer&&!busy&&!recording&&!acquiringMic&&speechPhase==="idle"){
  speak(latestAnswer.text,latestAnswer.metadata,latestAnswer.button);
 }
 syncMascot();
});
el("composer").addEventListener("submit",e=>{e.preventDefault();ask(question.value)});
question.addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();ask(question.value)}});
document.addEventListener("click",e=>{
 const policyLink=e.target.closest("[data-policy]");
 if(policyLink){e.preventDefault();openPolicy(policyLink.dataset.policy,policyLink.dataset.section);return}
 const b=e.target.closest("button");if(!b||b.disabled)return;
 if(b.dataset.conversationId)loadConversation(b.dataset.conversationId);
 else if(b.id==="history-toggle"){const expanded=document.querySelector(".sidebar").classList.toggle("history-open");b.setAttribute("aria-expanded",String(expanded))}
 else if(b.id==="hero-voice")mic.click();
 else if(b.id==="start-chat")question.focus();
 else if(b.id==="new-chat")resetConversation();
 else if(b.dataset.question)ask(b.dataset.question);
 else if(b.dataset.draft&&!busy&&!recording&&!acquiringMic){question.value=b.dataset.draft;resizeInput();question.focus();question.setSelectionRange(question.value.length,question.value.length)}
});

function setRecording(value){recording=value;mic.classList.toggle("recording",value);mic.setAttribute("aria-label",value?"Stop recording":"Speak your question");mic.title=value?"Stop recording":"Speak your question";el("recording-strip").hidden=!value;lockControls()}
async function serverRecord(){
 if(recording){if(recorder?.state==="recording")recorder.stop();return}
 if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){status("Recording is not supported in this browser. Try Chrome or Edge.");return}
 acquiringMic=true;lockControls();
 try{
  stream=await navigator.mediaDevices.getUserMedia({audio:true});recorder=new MediaRecorder(stream);const chunks=[];
  const owner=DEMO_EMPLOYEE;
  recorder.ondataavailable=e=>chunks.push(e.data);
  recorder.onstop=async()=>{
   clearTimeout(recordTimer);stream.getTracks().forEach(t=>t.stop());busy=true;setRecording(false);status("Transcribing with OpenAI Whisper...");
   let pending;
   try{
    const blob=new Blob(chunks,{type:recorder.mimeType||"audio/webm"});
    const form=new FormData();form.append("audio",blob,"recording");form.append("employee_id",owner);form.append("conversation_id",conversationId);
    el("welcome")?.remove();pending=addMessage("Processing your voice request","assistant",{status:"processing"});activity("Voice submitted","Processing audio","#006b73");
    const res=await fetch("/api/voice",{method:"POST",body:form});if(!res.ok)throw Error("Voice request failed");
    const data=await res.json();pending.remove();addMessage(data.transcript,"user");const item=addMessage(data.answer,"assistant",data);
    if(data.tts_provider==="openai"){status("Voice answer ready.");speak(data.answer,data,item.querySelector("[data-read]"))}else status("Voice generation unavailable. Select Read aloud to retry.");
    await saveIndicator(data);
   }catch{pending?.remove();status("OpenAI voice request failed. Try again or use text.")}
   finally{busy=false;lockControls()}
  };
  recorder.start();acquiringMic=false;setRecording(true);recordTimer=setTimeout(()=>{if(recorder?.state==="recording")recorder.stop()},30000);
  status("Recording with OpenAI · click microphone again to stop (30s max).");
 }catch{stream?.getTracks().forEach(t=>t.stop());acquiringMic=false;setRecording(false);status("Microphone unavailable. Check permissions or type.")}
}
mic.addEventListener("click",()=>{
 if(busy||acquiringMic)return;
 stopSpeech();
 if(supportsServer){serverRecord();return}
 if(!speech){status("Voice recognition needs Chrome/Edge or configured OpenAI voice.");return}
 if(recording){recognition.stop();return}
 recognition=new speech();recognition.lang="en-US";recognition.interimResults=false;recognition.maxAlternatives=1;
 recognition.onstart=()=>{acquiringMic=false;setRecording(true);status("Listening… speak your HR or IT question.")};
 recognition.onresult=e=>{const text=e.results[0][0].transcript;status("Voice transcript submitted.");setRecording(false);ask(text,"voice")};
 recognition.onerror=e=>{status("Voice recognition failed: "+e.error+(supportsServer?". Try recording again.":". Check microphone and browser support."));acquiringMic=false;setRecording(false);};
 recognition.onend=()=>{acquiringMic=false;setRecording(false)};
 try{acquiringMic=true;lockControls();recognition.start()}catch{acquiringMic=false;setRecording(false);status("Could not start voice recognition.")}
});
const voiceReady=fetch("/api/health").then(r=>{if(!r.ok)throw Error("Unavailable");return r.json()}).then(data=>{
 supportsServer=data.voice_provider==="openai";
 if(!activeHistoryId)status("Voice and text share the same safeguards.");
 el("connection").textContent=data.database==="sqlite"?"Local demo":"Online";
}).catch(()=>{el("connection").textContent="Offline";el("online-badge").classList.add("offline");status("Cannot reach Clerix. Refresh when the service is running.")});

// Always start on the welcome dashboard; past threads remain in Recent Conversations.
try{localStorage.removeItem("clerix.activeConversation.E101")}catch{}
refreshHistory();
syncMascot();
