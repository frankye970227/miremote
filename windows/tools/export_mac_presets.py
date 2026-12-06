"""Export the source project's small, data-only Swift preset grammar without Swift.

This is deliberately strict: unsupported syntax or missing category membership
fails instead of silently omitting a preset or binding.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/"Sources/MiRemote/Mapping/Presets.swift"
OUTPUT=ROOT/"windows/miremote_windows/data/mac_presets.json"
TOKEN=re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"""[\s\S]*?"""|"(?:\\.|[^"\\])*"|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|-?\d+|[()\[\]:,.]',re.MULTILINE)


class Parser:
    def __init__(self,text,symbols=None):
        self.tokens=[m.group() for m in TOKEN.finditer(text) if not m.group().startswith(("//","/*"))]
        self.index=0
        self.symbols=symbols or {}

    def peek(self):
        return self.tokens[self.index] if self.index<len(self.tokens) else None

    def take(self,expected=None):
        token=self.peek()
        if expected is not None and token!=expected:
            raise ValueError(f"Expected {expected}, got {token} at token {self.index}")
        self.index+=1
        return token

    def args(self):
        self.take("(")
        args,kwargs=[],{}
        while self.peek()!=")":
            if self.index+1<len(self.tokens) and self.tokens[self.index+1]==":":
                name=self.take()
                self.take(":")
                kwargs[name]=self.value()
            else:
                args.append(self.value())
            if self.peek()!=",":
                break
            self.take(",")
        self.take(")")
        return args,kwargs

    def value(self):
        token=self.take()
        if token=="[":
            items=[]
            result={}
            is_dict=False
            while self.peek()!="]":
                value=self.value()
                if self.peek()==":":
                    is_dict=True
                    self.take(":")
                    result[value]=self.value()
                else:
                    items.append(value)
                if self.peek()!=",":
                    break
                self.take(",")
            self.take("]")
            if is_dict and items:
                raise ValueError("Mixed Swift collection")
            return result if is_dict else items
        if token.startswith('"""'):
            return re.sub(r"\\\s*\n\s*","",token[3:-3]).strip()
        if token.startswith('"'):
            return json.loads(token)
        if re.fullmatch(r"-?\d+",token):
            return int(token)
        if token=="nil":
            return None
        if token==".":
            token=self.take()
        if token=="CodexQueuedMessage.actionName":
            return "codex_steer_queued"
        if token=="fileTransferMacro":
            return self.symbols[token]
        args,kwargs=self.args() if self.peek()=="(" else ([],{})
        if token in {"Preset","KeyBinding"}:
            if args:
                raise ValueError("Unexpected positional arguments")
            return kwargs
        if token=="ks":
            return {"type":"key_stroke","key":args[0],"mods":args[1] if len(args)>1 else []}
        if token=="switchAndFocus":
            return {"type":"macro","steps":[{"type":"system","value":args[0]},{"type":"delay","ms":250},{"type":"focus_input"}]}
        if token=="action":
            return args[0]
        kinds={"system":"system","layerToggle":"layer_toggle","focusInput":"focus_input","tabJump":"tab_jump","macro":"macro","delay":"delay","text":"text"}
        if token not in kinds:
            raise ValueError(f"Unsupported Swift expression: {token}")
        value={"type":kinds[token],**{k:v for k,v in kwargs.items() if v is not None}}
        if args:
            value["value"]=args[0]
        return value


def extract():
    text=SOURCE.read_text(encoding="utf-8")
    macro=re.search(r"private static let fileTransferMacro: Action =\s*",text)
    if not macro:
        raise ValueError("Missing fileTransferMacro")
    symbols={"fileTransferMacro":Parser(text[macro.end():]).value()}
    categories={}
    for category,array in (("work","workPresets"),("layers","layerPresets"),("media","mediaPresets"),("meetings","meetingPresets")):
        match=re.search(rf"static let {array}: \[Preset\] = \[([^\]]+)\]",text)
        if not match:
            raise ValueError(f"Missing source category {array}")
        for name in match.group(1).split(","):
            categories[name.strip()]=category
    presets={}
    for match in re.finditer(r"static let (\w+) = Preset\(",text):
        name=match.group(1)
        parser=Parser(text[match.end()-1:],symbols)
        args,value=parser.args()
        if args or name not in categories:
            raise ValueError(f"Uncategorized preset {name}")
        value["category"]=categories[name]
        value["sourceName"]=name
        presets[name]=value
    if set(presets)!=set(categories):
        raise ValueError("Source categories and exported presets differ")
    ordered=[presets[name] for category in ("work","layers","media","meetings") for name in categories if categories[name]==category]
    return {"repository":"https://github.com/frankye970227/miremote","commit":"5c7e037314a6b22284456bf98a24f89229163ce9","source":"Sources/MiRemote/Mapping/Presets.swift","sha256":hashlib.sha256(SOURCE.read_bytes()).hexdigest(),"presets":ordered}


if __name__=="__main__":
    result=extract()
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    OUTPUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(f"Exported {len(result['presets'])} source presets")
