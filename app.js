(() => {
  const $ = (id) => document.getElementById(id);
  const dialog = $("siteDialog");
  const sites = [];
  let editingSite = null;
  let authenticated = false;
  let updateCheckStarted = false;
  let updateCheckStarted = false;
  let currentLocalRoot = null;
  let currentLocalPath = ".";
  let selectedLocalPath = null;
  let selectedRemotePath = null;
  const API = "/api/v1";
  const pages = {
    transfer:["Transfer workspace","Connect to an engine to manage your files and transfers."],
    sites:["Site Manager","Create and organise your FTP, FTPS and SFTP connections."],
    queue:["Transfer queue","Monitor active, queued and completed transfers."],
    history:["Transfer history","Review previous transfer activity."]
  };
  function setEngine(online, label, detail) {
    $("engineDot").parentElement.classList.toggle("online", online);
    $("engineLabel").textContent = label;
    $("engineDetail").textContent = detail;
    $("engineMode").textContent = online ? "Local engine connected" : "Not connected";
  }
  async function checkEngine() {
    try {
      const response = await fetch("/api/health", {cache:"no-store"});
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      setEngine(true, "ENGINE ONLINE", data.service || "Local engine ready");
      $("engineDetail").textContent = data.capabilities?.connections ? "Authenticated engine ready" : "Engine online · secure setup/login required";
      $("chooseFolder").disabled = !isLoopbackHost();
      $("parentLocal").disabled = true;
    } catch (_) {
      setEngine(false, "ENGINE DISCONNECTED", "Start the TransferIQ engine to enable file operations");
    }
  }
  function csrfToken(){return document.cookie.split("; ").find(x=>x.startsWith("transferiq_csrf="))?.split("=").slice(1).join("=")||"";}
  async function api(path, options={}) {
    const headers={"Content-Type":"application/json",...(options.headers||{})};
    if(!["GET","HEAD"].includes((options.method||"GET").toUpperCase()))headers["X-CSRF-Token"]=csrfToken();
    const response=await fetch(API+path,{...options,headers,credentials:"same-origin"});
    if(response.status===401){authenticated=false;updateTransferActions();}
    if(!response.ok){let msg="Request failed ("+response.status+")";try{msg=(await response.json()).error?.message||msg;}catch(_){}throw new Error(msg);}
    return response.status===204?null:response.json();
  }
  function isLoopbackHost(){
    return location.hostname==="localhost" || location.hostname==="127.0.0.1" || location.hostname==="[::1]" || location.hostname==="::1";
  }
  function isSecureEngineOrigin(){
    return location.protocol==="https:" || (location.protocol==="http:" && isLoopbackHost());
  }
  async function ensureLogin(){
    try{await api("/auth/session");authenticated=true;updateTransferActions();triggerUpdateCheck();return true;}catch(e){if(!/Authentication required/.test(e.message))throw e;}
    if(isLoopbackHost()){
      try{
        const bootstrap=await api("/auth/local-setup-proof",{method:"POST"});
        const display_name=prompt("Welcome to TransferIQ. Choose an owner name:","TransferIQ Owner");
        if(display_name===null)return false;
        const password=prompt("Create your TransferIQ password (minimum 12 characters):");
        if(password===null)return false;
        const confirmation=prompt("Confirm your TransferIQ password:");
        if(confirmation===null)return false;
        if(password!==confirmation){alert("The passwords do not match.");return false;}
        await api("/auth/setup",{method:"POST",body:JSON.stringify({setup_proof:bootstrap.data.setup_proof,password,display_name})});
        authenticated=true;updateTransferActions();triggerUpdateCheck();return true;
      }catch(e){
        if(!/Owner setup is already complete/.test(e.message))throw e;
      }
    }
    const password=prompt("TransferIQ engine login password:");
    if(password===null)return false;
    await api("/auth/login",{method:"POST",body:JSON.stringify({password})});
    authenticated=true;updateTransferActions();triggerUpdateCheck();return true;
  }
  function protocolValue(){return $("protocol").value==="FTP"?"ftp":$("protocol").value==="FTPS"?"ftps_explicit":"sftp";}
  function renderProfiles(){
    const select=$("connectionSelect");select.replaceChildren(new Option("Select a saved connection",""));
    sites.forEach(site=>select.append(new Option(site.name+" · "+site.protocol.toUpperCase(),site.id)));
    renderSiteManager();
  }
  function renderSiteManager(){
    const list=$("savedSites");if(!list)return;list.replaceChildren();$("savedSiteCount").textContent=sites.length+" saved "+(sites.length===1?"connection":"connections");
    if(!sites.length){const empty=document.createElement("div");empty.className="empty-state";empty.textContent="No saved connections yet. Select New connection to add your first server.";list.append(empty);return;}
    sites.forEach(site=>{
      const row=document.createElement("div");row.className="saved-site-row";
      const info=document.createElement("div");info.className="saved-site-info";
      const name=document.createElement("strong");name.textContent=site.name;
      const details=document.createElement("span");details.textContent=site.protocol.toUpperCase()+" · "+site.username+"@"+site.host+":"+site.port+(site.secret_configured?" · Password saved":" · No password saved");
      info.append(name,details);
      const actions=document.createElement("div");actions.className="saved-site-actions";
      const edit=document.createElement("button");edit.type="button";edit.className="outline-button";edit.textContent="Edit";edit.addEventListener("click",()=>openEditSite(site.id));
      const remove=document.createElement("button");remove.type="button";remove.className="outline-button danger-button";remove.textContent="Delete";remove.addEventListener("click",()=>deleteSite(site));
      actions.append(edit,remove);row.append(info,actions);list.append(row);
    });
  }
  async function loadProfiles(){
    if(!authenticated)return;
    try{const result=await api("/connections");sites.splice(0,sites.length,...result.data);renderProfiles();}
    catch(e){$("pageSubtitle").textContent="Could not load saved sites: "+e.message;}
  }
  let queueRefreshInFlight=false;
  async function refreshQueue(){
    if(!authenticated||queueRefreshInFlight)return;
    queueRefreshInFlight=true;
    try{
      const result=await api("/transfers?limit=100");
      const rows=$("queueRows");rows.replaceChildren();
      $("queueCount").textContent=result.data.length+" items";
      $("queueEmpty").hidden=result.data.length>0;
      $("queueEmpty").textContent=result.data.length?"":"No transfer jobs have been queued yet.";
      result.data.forEach(job=>{
        const tr=document.createElement("tr");
        const file=document.createElement("td");const displayPath=job.direction==="upload"?job.source.path:job.destination.path;file.textContent=displayPath.split("/").pop()||displayPath;
        const direction=document.createElement("td");direction.textContent=job.direction==="upload"?"UPLOAD":"DOWNLOAD";
        const state=document.createElement("td");state.textContent=job.state;
        const progress=document.createElement("td");const transferred=Number(job.bytes_confirmed||0);const total=job.total_bytes==null?null:Number(job.total_bytes);if(job.state==="QUEUED"){progress.textContent="Waiting for worker";}else if(job.state==="COMPLETED"){progress.textContent=formatBytes(transferred)+" complete";}else if(job.state==="NEEDS_ATTENTION"){progress.textContent=job.conflict?"Resolve destination conflict":(job.error?.message||"Needs attention");}else if(transferred>0){progress.textContent=total&&total>0?formatBytes(transferred)+" / "+formatBytes(total):formatBytes(transferred)+" transferred";}else{progress.textContent=job.state;}
        if(job.staging){const note=document.createElement("small");note.className="staging-note";note.textContent="Staging file retained for inspection: "+job.staging.path;progress.append(document.createElement("br"),note);}
        tr.append(file,direction,state,progress);rows.append(tr);
      });
    }catch(e){$("queueEmpty").hidden=false;$("queueEmpty").textContent="Could not load transfer queue: "+e.message;}
    finally{queueRefreshInFlight=false;}
  }
  function openSiteDialog(){ editingSite=null;$("siteForm").reset();$("dialogTitle").textContent="New connection";$("protocol").disabled=false;$("password").required=false;$("password").placeholder="Password is stored only in the secure OS vault";$("saveSite").textContent="Save profile";$("port").value=$("protocol").value==="SFTP"?"22":"21";dialog.showModal(); }
  function openEditSite(id){
    const site=sites.find(item=>item.id===id);if(!site)return;editingSite=site;
    $("siteForm").reset();$("dialogTitle").textContent="Edit connection";$("siteName").value=site.name;
    $("protocol").value=site.protocol==="ftp"?"FTP":site.protocol==="ftps_explicit"?"FTPS":"SFTP";
    $("protocol").disabled=true;$("host").value=site.host;$("port").value=site.port;$("username").value=site.username;
    $("password").required=false;$("password").placeholder="Leave blank to keep the saved password";
    $("saveSite").textContent="Update connection";dialog.showModal();
  }
  async function deleteSite(site){
    if(!window.confirm("Delete the saved connection “"+site.name+"”? This removes its saved profile and stored credential. Existing transfer history is not deleted."))return;
    try{
      await api("/connections/"+encodeURIComponent(site.id),{method:"DELETE",headers:{"If-Match":String(site.version)}});
      if($("connectionSelect").value===site.id){$("connectionSelect").value="";$("connectionSelect").dispatchEvent(new Event("change"));}
      await loadProfiles();
    }catch(e){alert("Could not delete connection: "+e.message);if(/version conflict/i.test(e.message))await loadProfiles();}
  }
  $("newSite").addEventListener("click",openSiteDialog);
  $("openSites").addEventListener("click",()=>document.querySelector('[data-view="sites"]').click());
  $("engineConnect").addEventListener("click",async()=>{await checkEngine();try{if(await ensureLogin()){await loadProfiles();await refreshQueue();await refreshLocalRoots();}}catch(e){alert(e.message);}});
  $("protocol").addEventListener("change",()=>{$("port").value=$("protocol").value==="SFTP"?"22":"21";});
  $("siteForm").addEventListener("submit",async event=>{
    event.preventDefault();
    const site={name:$("siteName").value.trim(),protocol:protocolValue(),host:$("host").value.trim(),port:Number($("port").value),username:$("username").value.trim()};
    if(!site.name||!site.host||!site.username){alert("Please enter the site name, host and username.");return;}
    try{
      if(!isSecureEngineOrigin()){alert("Profile login and saving require HTTPS, or the trusted same-origin localhost app.");return;}
      if(!await ensureLogin())return;
      const password=$("password").value;
      let saved;
      if(editingSite){
        const patch={name:site.name,host:site.host,port:site.port,username:site.username};
        const result=await api("/connections/"+encodeURIComponent(editingSite.id),{method:"PATCH",headers:{"If-Match":String(editingSite.version)},body:JSON.stringify(patch)});
        saved=result.data;
      }else{
        const result=await api("/connections",{method:"POST",body:JSON.stringify(site)});saved=result.data;
      }
      if(password){
        try{await api("/connections/"+encodeURIComponent(saved.id)+"/credential",{method:"POST",body:JSON.stringify({method:"password",password})});}
        catch(e){alert((editingSite?"Connection updated":"Profile saved")+", but its password was not updated in the secure OS vault: "+e.message);}
      }
      dialog.close();editingSite=null;await loadProfiles();
      $("pageTitle").textContent="Site Manager";
      $("password").value="";$("protocol").disabled=false;
      document.querySelector('[data-view="sites"]').click();
    }catch(e){alert("Could not save connection: "+e.message);}
  });
  function currentSite(){return sites.find(x=>x.id===$("connectionSelect").value);}
  function updateTransferActions(){
    const site=currentSite();
    $("uploadSelected").disabled=!(authenticated&&site&&currentLocalRoot&&selectedLocalPath);
    $("downloadSelected").disabled=!(authenticated&&site&&currentLocalRoot&&selectedRemotePath);
  }
  function showRemoteMessage(title,detail){selectedRemotePath=null;const box=document.createElement("div");box.className="empty-state";const strong=document.createElement("strong");strong.textContent=title;const p=document.createElement("p");p.textContent=detail;box.append(strong,p);$("remoteFiles").replaceChildren(box);updateTransferActions();}
  let currentRemotePath="/";
  function parentRemotePath(path){const clean=path.replace(/\/+$/,"")||"/";if(clean==="/")return "/";const index=clean.lastIndexOf("/");return index<=0?"/":clean.slice(0,index);}
  function joinRemotePath(base,name){return (base==="/"?"":base.replace(/\/+$/,""))+"/"+name;}
  function renderRemoteListing(listing){
    const container=$("remoteFiles");container.replaceChildren();currentRemotePath=listing.path||"/";
    selectedRemotePath=null;
    $("remotePath").textContent=(currentSite()?.host||"")+":"+(currentSite()?.port||"")+currentRemotePath;
    $("parentRemote").disabled=currentRemotePath==="/";
    if(!listing.entries.length){showRemoteMessage("Directory is empty","No files or folders were returned by the server.");return;}
    listing.entries.forEach(entry=>{
      const row=document.createElement("div");row.className="file-row";
      const name=document.createElement("button");name.type="button";name.className="remote-entry-name";
      name.textContent=(entry.kind==="directory"?"▰  ":"▤  ")+entry.name;
      name.disabled=entry.kind!=="directory"&&entry.kind!=="file";
      if(entry.kind==="directory")name.addEventListener("click",()=>browseRemote(joinRemotePath(currentRemotePath,entry.name)));
      else if(entry.kind==="file")name.addEventListener("click",()=>{
        selectedRemotePath=joinRemotePath(currentRemotePath,entry.name);
        container.querySelectorAll(".file-row").forEach(item=>item.classList.remove("selected"));
        row.classList.add("selected");updateTransferActions();
      });
      const size=document.createElement("span");size.className="file-size";
      size.textContent=entry.kind==="directory"?"Folder":entry.size_bytes==null?"—":formatBytes(entry.size_bytes);
      row.append(name,size);container.append(row);
    });
    updateTransferActions();
  }
  function showLocalMessage(title, detail){
    selectedLocalPath=null;updateTransferActions();
    const container=$("localFiles");container.innerHTML="";
    const state=document.createElement("div");state.className="empty-state";
    const strong=document.createElement("strong");strong.textContent=title;
    const paragraph=document.createElement("p");paragraph.textContent=detail;
    state.append(strong,paragraph);container.append(state);
  }
  async function refreshLocalRoots(){
    if(!await ensureLogin())return;
    selectedLocalPath=null;
    try{
      const result=await api("/files/roots");
      const roots=result.data||[];
      const container=$("localFiles");container.innerHTML="";
      if(!roots.length){showLocalMessage("No approved folders","Choose folder to grant TransferIQ access to a folder on this computer.");return;}
      roots.forEach(root=>{
        const row=document.createElement("div");row.className="file-row";
        const open=document.createElement("button");open.type="button";open.className="remote-entry-name";
        open.textContent="▰  "+root.display_name;open.addEventListener("click",()=>browseLocal(root.id,"."));
        const details=document.createElement("span");details.className="file-size";details.textContent=root.permissions.join(" · ");
        const revoke=document.createElement("button");revoke.type="button";revoke.className="outline-button";revoke.textContent="Revoke";
        revoke.addEventListener("click",async()=>{
          if(!window.confirm("Revoke TransferIQ access to "+root.display_name+"? Existing transfers using this folder may need attention."))return;
          revoke.disabled=true;
          try{
            await api("/files/roots/"+encodeURIComponent(root.id),{method:"DELETE"});
            if(currentLocalRoot===root.id){currentLocalRoot=null;currentLocalPath="."; $("localPath").textContent="Browser-selected files";}
            await refreshLocalRoots();
          }catch(e){window.alert("Could not revoke folder access: "+e.message);revoke.disabled=false;}
        });
        row.append(open,details,revoke);container.append(row);
      });
      updateTransferActions();
    }catch(e){showLocalMessage("Local folders unavailable",e.message);}
  }
  async function chooseLocalFolder(){
    if(!isLoopbackHost()){showLocalMessage("Local engine required","Folder selection is available only when this app is opened from the local TransferIQ engine.");return;}
    if(!window.confirm("TransferIQ will be able to list and read files, and create or rename files inside the folder you choose. It will not be granted delete access. Continue to the folder picker?"))return;
    if(!await ensureLogin())return;
    await refreshLocalRoots();
    const button=$("chooseFolder");button.disabled=true;
    try{
      const selection=await api("/files/roots/selection",{method:"POST",body:"{}"});
      if(selection.data?.cancelled)return;
      const result=await api("/files/roots",{method:"POST",body:JSON.stringify({
        display_name:selection.data.display_name,
        selection_handle:selection.data.selection_handle,
        permissions:["browse","read","write","rename"]
      })});
      await refreshLocalRoots();
      await browseLocal(result.data.id,".");
    }catch(e){showLocalMessage("Could not add folder",e.message);}
    finally{button.disabled=!isLoopbackHost();}
  }
  async function browseLocal(rootId,path="."){
    try{
      if(!authenticated&&!await ensureLogin())return;
      const result=await api("/files/local/"+encodeURIComponent(rootId)+"?path="+encodeURIComponent(path));
      currentLocalRoot=rootId;currentLocalPath=result.data.path;selectedLocalPath=null;
      $("localPath").textContent=result.data.path==="."?"Approved folder":result.data.path;
      $("parentLocal").disabled=result.data.path===".";
      const container=$("localFiles");container.innerHTML="";
      const entries=result.data.entries||[];
      if(!entries.length){showLocalMessage("Folder is empty","There are no files or subfolders at this location.");return;}
      entries.forEach(entry=>{
        const row=document.createElement("div");row.className="file-row";
        const name=document.createElement("button");name.type="button";name.className="remote-entry-name";
        name.textContent=(entry.kind==="directory"?"▰  ":"▤  ")+entry.name;
        name.disabled=entry.kind!=="directory"&&entry.kind!=="file";
        if(entry.kind==="directory")name.addEventListener("click",()=>browseLocal(rootId,path==="."?entry.name:path+"/"+entry.name));
        else if(entry.kind==="file")name.addEventListener("click",()=>{
          selectedLocalPath=path==="."?entry.name:path+"/"+entry.name;
          container.querySelectorAll(".file-row").forEach(item=>item.classList.remove("selected"));
          row.classList.add("selected");updateTransferActions();
        });
        const size=document.createElement("span");size.className="file-size";
        size.textContent=entry.kind==="directory"?"Folder":entry.size_bytes==null?"—":formatBytes(entry.size_bytes);
        row.append(name,size);container.append(row);
      });
      updateTransferActions();
    }catch(e){showLocalMessage("Could not browse local folder",e.message);}
  }
  async function queueSelectedTransfer(direction){
    const site=currentSite();
    if(!site||!currentLocalRoot){$("transferNotice").textContent="Choose a saved connection and an approved local folder first.";$("transferNotice").hidden=false;return;}
    if((direction==="upload"&&!selectedLocalPath)||(direction==="download"&&!selectedRemotePath))return;
    const button=direction==="upload"?$("uploadSelected"):$("downloadSelected");
    const localPath=direction==="upload"?selectedLocalPath:
      (currentLocalPath==="."?selectedRemotePath.split("/").pop():currentLocalPath+"/"+selectedRemotePath.split("/").pop());
    const remotePath=direction==="upload"
      ?joinRemotePath(currentRemotePath,selectedLocalPath.split("/").pop())
      :selectedRemotePath;
    button.disabled=true;
    $("transferNotice").hidden=false;
    $("transferNotice").textContent="Adding "+direction+" to the durable transfer queue…";
    try{
      const payload={
        operation:"copy",direction,
        source:direction==="upload"
          ?{kind:"local",root_id:currentLocalRoot,path:localPath}
          :{kind:"remote",connection_id:site.id,path:remotePath},
        destination:direction==="upload"
          ?{kind:"remote",connection_id:site.id,path:remotePath}
          :{kind:"local",root_id:currentLocalRoot,path:localPath},
        conflict_policy:"ask",verification:{mode:"size"}
      };
      await api("/transfers",{method:"POST",body:JSON.stringify(payload)});
      $("transferNotice").textContent=(direction==="upload"?"Upload":"Download")+" queued: "+(direction==="upload"?localPath:remotePath.split("/").pop());
      await refreshQueue();
      document.querySelector('[data-view="queue"]').click();
    }catch(e){
      $("transferNotice").textContent="Could not queue "+direction+": "+e.message;
      updateTransferActions();
    }
  }
  function parentLocalPath(path){
    if(!path||path===".")return ".";
    const parts=path.split("/");parts.pop();return parts.length?parts.join("/") : ".";
  }
  function formatBytes(value){if(value<1024)return value+" B";const units=["KB","MB","GB","TB"];let n=value/1024,i=0;while(n>=1024&&i<units.length-1){n/=1024;i++;}return n.toFixed(1)+" "+units[i];}
  async function browseRemote(path=currentRemotePath){const site=currentSite();if(!site){showRemoteMessage("Choose a connection","Select a saved site first.");return;}$('refreshRemote').disabled=true;showRemoteMessage("Connecting…","Requesting a remote directory listing from the engine.");try{const result=await api("/connections/"+encodeURIComponent(site.id)+"/browse?path="+encodeURIComponent(path));renderRemoteListing(result.data);$("remotePath").textContent=site.host+":"+site.port+result.data.path;}catch(e){showRemoteMessage("Could not list remote files",e.message);}finally{$("refreshRemote").disabled=false;}}
  $("connectionSelect").addEventListener("change",()=>{currentRemotePath="/";$("parentRemote").disabled=true;const site=currentSite();$("refreshRemote").disabled=!site;$("testConnection").disabled=!site;selectedRemotePath=null;updateTransferActions();if(site){$("remotePath").textContent=site.host+":"+site.port;showRemoteMessage("Ready to connect","Press Refresh to securely connect and load this server's directory.");}else{$("remotePath").textContent="Not connected";showRemoteMessage("No server connected","Choose a saved site and connect to view its remote files.");}});
  $("refreshRemote").addEventListener("click",()=>browseRemote("/"));
  $("parentRemote").addEventListener("click",()=>browseRemote(parentRemotePath(currentRemotePath)));
  async function testConnection(){const site=currentSite();if(!site){showRemoteMessage("Choose a connection","Select a saved site first.");return;}const button=$("testConnection");button.disabled=true;button.textContent="Testing…";try{const result=await api("/connections/"+encodeURIComponent(site.id)+"/test",{method:"POST",body:"{}"});showRemoteMessage("Connection successful",site.protocol.toUpperCase()+" · "+site.host+":"+site.port+" · "+result.data.root_entry_count+" root entries found.");}catch(e){showRemoteMessage("Connection test failed",e.message);}finally{button.disabled=false;button.textContent="✓ Test";}}
  $("testConnection").addEventListener("click",testConnection);

  document.querySelectorAll(".nav-item").forEach(button=>button.addEventListener("click",()=>{
    document.querySelectorAll(".nav-item").forEach(item=>item.classList.toggle("active",item===button));
    const [title,subtitle]=pages[button.dataset.view];$("pageTitle").textContent=title;$("pageSubtitle").textContent=subtitle;
    const view=button.dataset.view;
    $("siteManagerPanel").hidden=view!=="sites";$("panes").hidden=view==="sites";$("queuePanel").hidden=view==="sites";$("newSite").hidden=view!=="sites";
    if(view==="sites")loadProfiles();
    if(button.dataset.view==="queue"||button.dataset.view==="history")refreshQueue();
  }));
  $("chooseFiles").addEventListener("click",()=>{});
  $("chooseFolder").addEventListener("click",chooseLocalFolder);
  $("parentLocal").addEventListener("click",()=>{if(currentLocalRoot)browseLocal(currentLocalRoot,parentLocalPath(currentLocalPath));});
  $("uploadSelected").addEventListener("click",()=>queueSelectedTransfer("upload"));
  $("downloadSelected").addEventListener("click",()=>queueSelectedTransfer("download"));
  function triggerUpdateCheck(){if(updateCheckStarted)return;updateCheckStarted=true;checkForUpdates(true);}
  async function checkForUpdates(alreadyAuthenticated=false){
    if(!authenticated&&!alreadyAuthenticated){try{await ensureLogin();}catch(error){$("updateStatus").textContent="Update check unavailable · "+error.message;}return;}
    const button=$("checkUpdates"),status=$("updateStatus"),install=$("installUpdate"),pwaInstall=$("installPwaUpdate");
    button.disabled=true;button.textContent="Checking…";status.textContent="Checking latest stable release…";
    try{
      const result=await api("/updates/check"),data=result.data;
      let pwaCheck={data:{update_available:false}};try{pwaCheck=await api("/pwa-updates/check");}catch(_){}
      pwaInstall.hidden=!pwaCheck.data.update_available;
      pwaInstall.disabled=false;
      if(pwaCheck.data.update_available){status.textContent="Interface update available · "+pwaCheck.data.latest_version;status.dataset.state="available";install.hidden=true;}
      else if(data.update_available){
        status.textContent="Update available · "+data.latest_version;
        status.dataset.state="available";status.dataset.url=data.release_url||"";install.hidden=!data.can_install;install.disabled=false;install.textContent="Install update";
        status.title=data.release_notes||"A newer TransferIQ release is available.";
      }else{
        status.textContent=data.latest_version?"Up to date · "+data.current_version:"No stable release published yet";
        status.dataset.state="current";status.dataset.url="";install.hidden=true;
      }
    }catch(error){status.textContent="Update check unavailable · "+error.message;status.dataset.state="error";install.hidden=true;}
    finally{button.disabled=false;button.textContent="Check updates";}
  }
  $("checkUpdates").addEventListener("click",()=>checkForUpdates());

  $("installPwaUpdate").addEventListener("click",async()=>{
    const button=$("installPwaUpdate"),status=$("updateStatus");
    if(!confirm("Install the verified interface update now? Your transfer engine and saved data will not be replaced."))return;
    button.disabled=true;button.textContent="Updating…";status.textContent="Downloading and verifying changed interface files…";
    try{
      const result=await api("/pwa-updates/apply",{method:"POST",body:"{}"});
      status.textContent="Interface updated · "+result.data.version+" · "+result.data.files.length+" files";
      if("serviceWorker" in navigator){const registrations=await navigator.serviceWorker.getRegistrations();await Promise.all(registrations.map(registration=>registration.unregister()));}
      if("caches" in window){const keys=await caches.keys();await Promise.all(keys.map(key=>caches.delete(key)));}
      window.location.reload();
    }catch(error){status.textContent="Interface update failed · "+error.message;button.disabled=false;button.textContent="Update interface";}
  });
  $("installUpdate").addEventListener("click",async()=>{
    const button=$("installUpdate"),status=$("updateStatus");
    if(!confirm("Install this verified Linux update now? TransferIQ will restart. Make sure no other work is in progress."))return;
    button.disabled=true;button.textContent="Preparing…";status.textContent="Downloading and verifying update package…";
    try{
      const result=await api("/updates/apply",{method:"POST",body:"{}"});
      status.textContent="Update "+result.data.version+" started. The engine will restart after package verification.";
      button.textContent="Restarting…";
    }catch(error){status.textContent="Update not started · "+error.message;button.disabled=false;button.textContent="Install update";}
  });
  $("settingsButton").addEventListener("click",()=>alert("Engine settings will be available as the authenticated engine workflow is completed."));
  checkEngine();
  window.setInterval(checkEngine,5000);
  window.setInterval(()=>{if(authenticated)refreshQueue();},5000);
  if("serviceWorker" in navigator)window.addEventListener("load",()=>navigator.serviceWorker.register("/sw.js").catch(()=>{}));
})();