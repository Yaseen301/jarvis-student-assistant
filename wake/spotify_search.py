"""Voice requests for Spotify desktop. Use Spotify's own search and scoped controls."""
from difflib import SequenceMatcher
import os
import re
import time
import unicodedata
from urllib.parse import quote

from spotify_playback import APP, PLAYBACK, TRACK, logger
from windows_actions import app_windows


def music_query(text):
    s = " ".join(re.sub(r'[,!?“”"]+', ' ', text.casefold().strip(" .!?")).split())
    s = re.sub(r"^(?:(?:hey jarvis|jarvis|please|can you|could you|would you|will you|would you mind|go ahead and) )+", "", s)
    s = re.sub(r"(?: (?:please|for me|right now|now|thanks))+$", "", s)
    if PLAYBACK.fullmatch(s):
        return None
    s = re.sub(rf"^(?:(?:open(?: up)?|launch|start|go to) )?{APP} (?:(?:and then|and|then|please) )*", "", s)
    s = re.sub(rf" (?:on|using|in|through) {APP}$", "", s)
    m = re.fullmatch(r"(?:play(?: me)?|put on|start playing|listen to|i(?:'d like| want| wanna) to (?:hear|listen to)|i(?: am|\x27m) in the mood for|i wanna (?:hear|listen to)|let's (?:hear|listen to)|search(?: for)? and play|find and play|throw on|playing) (.+)", s)
    if not m:
        return None
    s = m[1].strip(" .'")
    if not s or re.search(r"\b(?:youtube|netflix|podcasts?|videos?|games?|apple music|my playlist|background video|rain sounds?)\b",s):
        return None
    if re.fullmatch(rf"{TRACK}|{APP}|it|that|this|the next song|the next track|the previous song|the last song",s):
        return None
    m = re.fullmatch(r"(?:(?:something|anything|some music|music|some songs|a (?:song|track)|songs|a little something) )?(?:by|from|for) (.+)",s)
    if m:
        return "", m[1]
    m = re.fullmatch(r"(?:some|a little|some more) (.+?)(?: music| songs)?",s)
    if m:
        return "",m[1]
    s = re.sub(r"^(?:(?:the |a )?(?:song|track) (?:called |named |titled )?|something called )","",s)
    m = re.fullmatch(r"(.+) (?:by|from) (.+)",s)
    if m:
        return m[1],m[2]
    return (s,"") if s else None


def key(s):
    return "".join(c for c in unicodedata.normalize("NFKD",s.casefold()) if c.isalnum())


def similar(a,b):
    a,b=key(a),key(b)
    return bool(a and b) and (a==b or (min(len(a),len(b))>=4 and SequenceMatcher(None,a,b).ratio()>=.81))


def match_result(title,artist,links):
    tracks=[name for name,url in links if "/track/" in url]
    artists=[name for name,url in links if "/artist/" in url]
    if tracks:
        actual=tracks[0]
        if artist and not any(similar(artist,x) for x in artists):
            return
        if title and not (similar(title,actual) or any(similar(title,actual+" for "+x) for x in artists) or similar(title,re.split(r" \(| \[| - ",actual)[0])
                          or any(similar(title,actual+" "+x) or similar(title,x+" "+actual) for x in artists)):
            return
        return actual, artists[0] if artists else ""
    if links and "/artist/" in links[0][1] and not (title and artist) and similar(artist or title,links[0][0]):
        return "",links[0][0]


def search_play(title,artist):
    import comtypes
    from comtypes.client import CreateObject, GetModule
    query=" ".join(filter(None,(title,artist)))
    if len(query)>160 or not key(query):
        return None
    comtypes.CoInitialize()
    try:
        u=GetModule("UIAutomationCore.dll")
        a=CreateObject(u.CUIAutomation8,interface=u.IUIAutomation2)
        a.ConnectionTimeout=a.TransactionTimeout=1200
        prop=a.CreatePropertyCondition
        named=lambda name:prop(u.UIA_NamePropertyId,name)
        kind=lambda typ:prop(u.UIA_ControlTypePropertyId,typ)
        desc=u.TreeScope_Descendants
        def elements(parent,typ):
            items=parent.FindAll(desc,kind(typ))
            return [items.GetElement(i) for i in range(items.Length)]
        def links(parent):
            return [(el.CurrentName or "",el.GetCurrentPropertyValue(u.UIA_ValueValuePropertyId) or "")
                    for el in elements(parent,u.UIA_HyperlinkControlTypeId)]
        def current_query(window):
            return any(key(e.GetCurrentPropertyValue(u.UIA_ValueValuePropertyId) or "")==key(query)
                       for typ in (u.UIA_ComboBoxControlTypeId,u.UIA_EditControlTypeId)
                       for e in elements(window,typ))

        previous=None
        for handle,_,_,owners in app_windows():
            if "spotify.exe" in owners:
                try:
                    prior=a.ElementFromHandle(handle)
                    grid=prior.FindFirst(desc,named("Search results"))
                    if grid and not current_query(prior):
                        old=grid.FindAll(u.TreeScope_Children,a.CreateTrueCondition())
                        if old.Length:
                            previous=links(old.GetElement(0))
                except comtypes.COMError:
                    pass
        os.startfile("spotify:search:"+quote(query,safe=""))
        deadline=time.monotonic()+10
        seen=None
        while time.monotonic()<deadline:
            time.sleep(.18)
            for handle,_,_,owners in app_windows():
                if "spotify.exe" not in owners:
                    continue
                try:
                    window=a.ElementFromHandle(handle)
                    if not current_query(window):
                        continue
                    grids=window.FindAll(desc,named("Search results"))
                    if not grids.Length:
                        continue
                    # The search field updates before the results. Wait for a stable page.
                    groups=[grids.GetElement(j).FindAll(u.TreeScope_Children,a.CreateTrueCondition())
                            for j in range(min(4,grids.Length))]
                    signature=[links(group.GetElement(0)) for group in groups if group.Length]
                    if not signature or not signature[0]:
                        continue
                    if signature[0]==previous and time.monotonic()<deadline-7:
                        continue
                    if seen!=signature:
                        seen,since=signature,time.monotonic()
                        continue
                    if time.monotonic()-since < .45:
                        continue
                    top_name,top_url=signature[0][0]
                    corrected=top_name if "/artist/" in top_url else ""
                    choices=[]
                    for group in groups:
                        for i in range(min(group.Length,8)):
                            row=group.GetElement(i)
                            data=links(row)
                            if not data:
                                continue
                            song,url=data[0]
                            if "/album/" in url:
                                # Spotify gives singles album URLs, even in song results.
                                if not any((e.CurrentName or "").startswith("Single ")
                                           for e in elements(row,u.UIA_DataItemControlTypeId)):
                                    continue
                            elif "/track/" not in url:
                                continue
                            artists=[n for n,href in data if "/artist/" in href]
                            if not artists or not song:
                                continue
                            # Keep an exact title/artist match when available. Otherwise
                            # trust Spotify's first song, preferring its corrected artist.
                            priority=2
                            if match_result(title,artist,[(song,"/track/")]+data[1:]):
                                priority=0
                            elif corrected and corrected in artists:
                                priority=1
                            if priority and signature[0]==previous and time.monotonic()<deadline-5:
                                continue
                            choices.append((priority,row,data,song,artists[0]))
                            if priority==0 or (priority==1 and not (title and artist)):
                                break
                        else:
                            continue
                        break
                    if not choices and time.monotonic()-since>3:
                        return None
                    for _,row,data,song,performer in sorted(choices,key=lambda item:item[0]):
                        if not current_query(window):
                            return None
                        for button in elements(row,u.UIA_ButtonControlTypeId):
                            if button.CurrentName not in ("Play","Play "+(song or performer),"Pause","Pause "+(song or performer)):
                                continue
                            if not button.CurrentIsEnabled or links(row)!=data:
                                continue
                            if button.CurrentName.startswith("Play"):
                                button.GetCurrentPattern(u.UIA_InvokePatternId).QueryInterface(u.IUIAutomationInvokePattern).Invoke()
                            for _ in range(22):
                                time.sleep(.18)
                                bar=window.FindFirst(desc,named("Now playing bar"))
                                if bar and bar.FindFirst(desc,named("Pause")):
                                    now=links(bar)
                                    if (now and (not song or similar(song,now[0][0]))
                                            and (not performer or any(similar(performer,n) for n,url in now if "/artist/" in url))):
                                        return "Playing "+(song+" by "+performer if song and performer else song or performer)+"."
                            return "I selected it in Spotify, but couldn't verify playback."
                except comtypes.COMError:
                    continue
    except Exception:
        logger.warning("Spotify search unavailable",exc_info=True)
    finally:
        comtypes.CoUninitialize()
    return None
