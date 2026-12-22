"use strict";
{
const cfg = /*JOB*/null;
const log = msg => mirv.message(cfg.tag+" "+msg+"\n");
const cmd = text => mirv.exec(text);
// Offline playback only. Seeking can reset prediction before spectator selection.
// This process exits after one take. Never force a guessed value on normal play.
const disablePrediction = () => cmd("cl_demo_predict 0");
let demoReady=false, seekReady=false;
// HLAE styles apply to existing Panorama panels in this offline process only.
// Seeking or changing spectator mode can recreate the HUD. Never mute game audio.
function hideOverlays(){
    // TrueView is a status row, independent of the native kill feed.
    cmd("mirv_panorama panelStyle panelId=trueview_row opacity=0");
    for(const name of ["CSGOHudHintText","CSGOHudProgressBar","CSGOHudWinPanel"]){
        cmd("mirv_panorama panelStyle panelClassName="+name+" opacity=0");
    }
}
const get = h => mirv.getEntityFromIndex(mirv.getHandleEntryIndex(h));
function steam(c){
    try {
        const v=c.getSteamId();
        if(typeof v==="bigint" || typeof v==="string") return String(v);
        if(cfg.steam && typeof v==="number" && v===Number(cfg.steam))return cfg.steam;
    } catch(e){}
    return "";
}
function matches(c){
    const id=steam(c);
    if(cfg.steam && /^[1-9][0-9]{16}$/.test(id))return id===cfg.steam;
    const names=cfg.names||[cfg.name];
    const raw=typeof c.getPlayerName==="function"?c.getPlayerName():"";
    return [raw,c.getSanitizedPlayerName()].some(n=>{
        const clean=(n||"").trim().toLowerCase().replace(/\s+/g," ");
        return names.includes(clean) || (cfg.alternate && clean===cfg.alternate);
    });
}
let phase=0, last=-1, slot=0, seen=false, samples=0, clock=null, exitAt=0;
function observer(){
    const c=mirv.getEntityFromSplitScreenPlayer(0);
    return c && get(c.getPlayerPawnHandle());
}
function locked(){
    const p=observer();
    if(!p) return false;
    if(cfg.keys.length) return seen && p.getObserverMode()===4;
    const pawn=get(p.getObserverTargetHandle());
    const c=pawn && get(pawn.getPlayerControllerHandle());
    return p.getObserverMode()===2 && !!c && matches(c);
}
function view(t){
    const keys=cfg.keys;
    let i=1;
    while(i<keys.length-1 && keys[i].tick<t) i++;
    const a=keys[i-1], b=keys[i];
    const f=Math.max(0,Math.min(1,(t-a.tick)/(b.tick-a.tick)));
    const mix=(x,y)=>x+(y-x)*f;
    const [x,y,z]=a.xyz.map((n,j)=>mix(n,b.xyz[j]));
    const [X,Y,Z]=a.look_at.map((n,j)=>mix(n,b.look_at[j]));
    return {x,y,z,rX:Math.atan2(z-Z,Math.hypot(x-X,y-Y))*180/Math.PI,
            rY:Math.atan2(Y-y,X-x)*180/Math.PI,rZ:mix(a.roll,b.roll),fov:mix(a.fov,b.fov)};
}
if(cfg.keys.length) mirv.events.cViewRenderSetupView.on("cine.view",()=>{
    // Hold the camera through the final encoder callback before restoring HUD.
    if(phase===4 && samples>0) return view(cfg.end);
    if(phase!==2 && phase!==3) return;
    if(!seen){seen=true;log("VIEW");}
    const t=mirv.getDemoTick();
    if(phase===2) return view(t);
    if(clock===null) clock=mirv.getDemoTime()*cfg.rate;
    const smooth=clock+samples++*cfg.rate/cfg.fps;
    return view(Math.abs(smooth-t)<3?smooth:t);
});
const reset=(cfg.keys.length?"cl_drawhud 1":"cl_draw_only_deathnotices 0")+
    (cfg.leave?"; "+cfg.leave:"");
function finish(t,reason){
    if(phase===3) cmd("mirv_streams record end");
    if(phase===2 || phase===3) restore=true;
    log(reason+" "+t+" "+samples);
    phase=4;
    exitAt=t+80;
}
let restore=false;
mirv.events.clientFrameStageNotify.on("cine.control",e=>{
    if(e.isBefore||!mirv.isPlayingDemo()) return;
    const t=mirv.getDemoTick();
    if(t===undefined||t===last) return;
    last=t;
    if(!demoReady){
        disablePrediction();
        demoReady=true;
    }
    if(phase===0 && t>75){
        phase=1;
        cmd("mirv_endofmatch 0");
        hideOverlays();
        log("SEEK "+cfg.seek);
        cmd("demo_gototick "+cfg.seek);
        return;
    }
    if(phase===1 && t>=cfg.seek && t<cfg.begin){
        if(!seekReady){
            disablePrediction();
            seekReady=true;
        }
        if(!slot){
            for(let i=1;i<=64;i++){
                const c=mirv.getEntityFromIndex(i);
                if(c && c.isPlayerController() && matches(c)){
                    if(slot) return finish(t,"AMBIGUOUS");
                    slot=i;
                }
            }
        }
        if(!slot){
            if(t%64===0)mirv.message("CINE_FOCUS waiting for identity\n");
            return;
        }
        if(!cfg.keys.length && !locked()){
            if(t%12===0){
                // Some recordings use a different observer index. Check the resolved pawn each tick.
                const until=cfg.begin-t;
                const idx=until>132?slot:until>72?Math.max(1,slot-1):Math.min(64,slot+1);
                const p=observer();
                const mode=p?p.getObserverMode():-1;
                mirv.message("CINE_FOCUS "+slot+" mode "+mode+" request "+idx+"\n");
                cmd("spec_player "+idx+(mode!==2?"; spec_mode 2":""));
            }
            return;
        }
        phase=2;
        log((cfg.keys.length?"CAM ":"POV ")+t);
        const hud=cfg.keys.length?"cl_drawhud 0; spec_player "+slot:"cl_draw_only_deathnotices 1";
        cmd("demoui; "+hud+(cfg.enter?"; "+cfg.enter:"")+
            "; mirv_streams record screen enabled 1; mirv_streams settings edit afxDefault settings afxFfmpegYuv420p"+
            '; mirv_streams record name "' + cfg.out + '"; mirv_streams record fps '+cfg.fps);
        hideOverlays();
    }
    if(phase===2 && cfg.keys.length && t>=cfg.seek+56 && t<cfg.begin && t%20===0 && !locked()) cmd("spec_mode 4");
    if(phase<3 && t>=cfg.begin){
        if(phase!==2 || !locked() || t>cfg.begin+4) return finish(t,"ABORT");
        phase=3;
        log("START "+t);
        disablePrediction();
        hideOverlays();
        cmd("mirv_streams record start");
    }
    if(phase===3){
        if(t>=cfg.end) return finish(t,"STOP");
        if(!locked()) return finish(t,"LOST");
    }
    if(phase===4 && t>=exitAt){
        cmd("mirv_endofmatch 1");
        if(restore) cmd(reset);
        phase=5;
        log("EXIT");
        cmd("quit");
    }
});
log("LOADED");
}
