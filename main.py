import copy
import json
import os
import random
import ssl
import string
import subprocess
import sys
import threading
import traceback
from hashlib import sha256
from os import makedirs
from random import shuffle
from subprocess import Popen, PIPE
from typing import Annotated

import uvicorn
from fastapi import FastAPI, Form, UploadFile, File
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from starlette.responses import StreamingResponse, JSONResponse

pyPath = "./python-submissions/"

teamsJsonPath = "./teams.json"

adminPW = "".join([random.choice(string.ascii_letters + string.digits) for _ in range(16)])

compileTimeout = 10


testCode = "./examples/TestBot.py"
examplesDir = "./examples/"

TournamentMultiplier = 50
TEST_COUNT = 100

BoardSize = 16
MovesPerRound = 20
PlayerCount = 4

USE_ISOLATE = True
USE_DOCKER = True

NUM_THREADS = 3

if USE_ISOLATE:
    from isolate_program_handler import IsolateProgramHandler

makedirs(pyPath, exist_ok=True)

if not os.path.exists(teamsJsonPath):
    with open(teamsJsonPath, "w") as f:
        f.write("{}")

with open(teamsJsonPath, "r") as f:
    teams = json.load(f)

scores = {}
muCount = 0
playedGames = 0


class ProgramHandler:
    def __init__(self, path: str, i :int) -> None:
        self.path = path
        self.i = i

        cmd = [
            "docker", "run", "--rm", "-i", "--init",
            "--network", "none",
            "-v", f"{os.path.abspath(path)}:/app/program:ro",
            ("python:3.13-slim" if path.endswith(".py") else "ubuntu:latest"),
            ("python" if path.endswith(".py") else "/app/program")
        ]

        if path.endswith(".py"):
            cmd.append("/app/program")

        cmd.append(f"#{os.path.basename(path)}")

        if not USE_DOCKER:
            if path.endswith(".py"):
                cmd = [sys.executable, path]
            else:
                cmd = [path]

        self.p = Popen(cmd, stdin=PIPE, stdout=PIPE, stderr=PIPE, text=True, bufsize=1)

    def send(self, board: list[list[int]]) -> None:
        for row in reversed(board):
            self.p.stdin.write(" ".join(map(str, map(lambda c: 0 if c == 0 else ((c-1)+PlayerCount-self.i)%PlayerCount + 1, row))) + "\n")
            self.p.stdin.flush()

    def getOutput(self) -> tuple[str,int]:
        result = self.p.stdout.readline()
        if result == "":
            # Check if the process died
            retcode = self.p.poll()
            if retcode is not None:
                err = self.p.stderr.read()
                raise Exception(f"Subprocess {self.path} exited with code {retcode}.\nStderr:\n{err}")
            else:
                raise Exception(f"No output received from subprocess {self.path}")

        try:
            moveCode = result.strip()[0]
        except:
            raise Exception(f"{result.strip()} is no valid move")
        if moveCode not in {"r","c"}:
            raise Exception(f"{result.strip()} is no valid move, move has to start with 'r'/'c'")

        try:
            n = int(result.strip().split(" ")[1])
        except:
            raise Exception(f"{result.strip()} is no valid move")

        if not (0 <= n < BoardSize):
            raise Exception(f"{n} has to be in [0,{BoardSize})")

        return moveCode, n

    def __del__(self):
        try:
            self.p.terminate()
        except Exception:
            pass


def floodfill(board, startX, startY, color):
    if color == 0: return 0
    queue = [(startX,startY)]
    board[startY][startX] = 0
    ret = 1
    while queue:
        x,y = queue.pop(0)
        for nx, ny in ((x,y+1),(x,y-1),(x-1,y),(x+1,y)):
            if not (0 <= nx < BoardSize and 0 <= ny < BoardSize): continue
            if board[ny][nx] != color: continue
            queue.append((nx,ny))
            ret += 1
            board[ny][nx] = 0
    return ret

def game(paths):
    if len(paths) != PlayerCount: raise Exception(f"You need {PlayerCount} paths {len(paths)} were given")
    try:
        if USE_ISOLATE:
            p = [IsolateProgramHandler(paths[i], i) for i in range(PlayerCount)]
        else :
            p = [ProgramHandler(paths[i], i) for i in range(PlayerCount)]

        board = [[0 for _ in range(BoardSize)] for _ in range(BoardSize)]

        for _ in range(MovesPerRound):
            moves = [None for _ in range(PlayerCount)]
            for i in range(PlayerCount):
                try:
                    p[i].send(board)
                except Exception as e:
                    yield True, -1, [i], "Error passing the input to program: " + traceback.format_exc()
                    return
            for i in range(PlayerCount):
                try:
                    moves[i] = p[i].getOutput()
                except Exception as e:
                    yield True, -1, [i], "Error getting the output of program: " + traceback.format_exc()
                    return

            for i in range(PlayerCount):
                m, n = moves[i]
                if m == "r":
                    for j in range(BoardSize):
                        if board[n][j] == 0:
                            board[n][j] = -1 - i
                        elif board[n][j] < 0:
                            board[n][j] = -2 - PlayerCount
                if m == "c":
                    for j in range(BoardSize):
                        if board[j][n] == 0:
                            board[j][n] = -1 - i
                        elif board[j][n] < 0:
                            board[j][n] = -2 - PlayerCount
            for i in range(PlayerCount):
                m, n = moves[i]
                if m == "r":
                    for j in range(BoardSize):
                        if board[n][j] == -2 - PlayerCount:
                            board[n][j] = 0
                        elif board[n][j] < 0:
                            board[n][j] = -board[n][j]
                if m == "c":
                    for j in range(BoardSize):
                        if board[j][n] == -2 - PlayerCount:
                            board[j][n] = 0
                        elif board[j][n] < 0:
                            board[j][n] = - board[j][n]

            yield False, moves, board, "game state"

            if all([all(row) for row in board]):
                break

        maxConnectedCells = 0
        bestColors = set()

        # grading
        for i in range(BoardSize):
            for j in range(BoardSize):
                currColor = board[i][j]
                cc = floodfill(board,j,i, currColor)
                if cc == maxConnectedCells:
                    bestColors.add(currColor)
                elif cc > maxConnectedCells:
                    maxConnectedCells = cc
                    bestColors = {currColor}

        yield True, 1, list(map(lambda c: c-1 ,bestColors)), "win"
    finally:
        del p



def testProgram(path: str):
    for i in range(TEST_COUNT):
        try:
            j = random.randrange(0, 4)

            paths = [(path if i == j else testCode) for i in range(PlayerCount)]

            outcome, programs, value = None, None, None
            for cs in game(paths):
                _, outcome, programs, value = cs

            if outcome == -1 and j in programs:
                yield False, value
            else:
                yield True, 100*(i + 1)/TEST_COUNT

        except Exception as e:
            yield False, str(e) + " \n(either that's my fault or you messed up very badly)"
            return


def allPrograms():
    return [pyPath + f for f in os.listdir(pyPath) if os.path.isfile(os.path.join(pyPath, f)) and f.endswith(".py") and not f.endswith(".temp.py")]


app = FastAPI()


@app.get("/", response_class=HTMLResponse)
async def root():
    with open("./html/index.html") as f:
        return f.read()


def testUpload(path):
    yield "<h4>Testing upload</h4>", True
    yield '<progress id="pb" max="100" value="0"></progress>', True
    yield "<script>pb = document.getElementById('pb')</script>", True

    for tr in testProgram(path):
        testSuccess, value = tr
        if testSuccess:
            yield f"<script>pb.value={value}</script>", True
        else:
            yield f"<p style='color:red'><b>Error<b> your program didn't pass the tests. But created this Error:<br><code>{value}</code></p><p>Note that these tests shouldn't be a challenge but just find potential flaws in your code. Your code is tested in ${TEST_COUNT}$ random games (every input your program gets, is an input that actually could occur in the game).</p>", True
            yield "<br><a href='/'><button>Return to start page</button></a></body></html>", False
            return

    yield "<p>All tests successful.<p>", True
    return

# PYTHON
@app.post("/upload.py", response_class=HTMLResponse)
async def wrapperUploadPy(team: Annotated[str, Form()], pw: Annotated[str, Form()], file: UploadFile = File(...)):
    return StreamingResponse(uploadPy(team, pw, file), media_type="html")


def uploadPy(team: str, pw: str, file: UploadFile = File(...)):
    with open("./html/preset.html") as f:
        yield f.read()

    if team not in teams.keys() or teams[team] != pwHash(pw):
        yield "<h1>Invalid credentials</h1> Either the team name or the password is wrong."
        return

    yield "<h2>Submitting python file</h2>"
    yield "<h4>Uploading ...</h4>"
    try:
        with open(pyPath + team + ".temp.py", "wb") as f:
            f.write(file.file.read())
    except Exception as e:
        yield f"There was an error uploading the file:\n {e}"
        yield "<br><a href='/'><button>Return to start page</button></a></body></html>"
        return
    finally:
        file.file.close()

    yield "<p>Upload successful</p>"

    for t in testUpload(pyPath + team + ".temp.py"):
        value, ok = t
        yield value
        if not ok:
            return

    yield "<h3>Saving file</h3>"
    deleteTeamSubmissions(team)
    os.replace(pyPath + team + ".temp.py", pyPath + team + ".py")
    yield "<p>Saving successful<p>"

    yield "<h3>Done!<h3>"
    yield "<p>You can now return to start page.</p>"
    yield "<a href='/'><button>Return</button></a>"

    yield "</body></html>"
    return


@app.get("/randomGameDisplay", response_class=HTMLResponse)
async def randomGameDisplay():
    with open("./html/random-game.html") as f:
        return f.read()


@app.get("/randomGameLog", response_class=HTMLResponse)
async def randomGameLog():
    with open("./html/log.html") as f:
        return f.read()


@app.get("/background.jpeg")
async def background():
    def iterfile():
        with open("./assets/background.jpeg", mode="rb") as file_like:
            yield from file_like

    return StreamingResponse(iterfile(), media_type="jpeg")


def getAllMatchUps():
    for mu in getAllMatchUpsWithFixedSize(allPrograms(), PlayerCount):
        yield mu


def getRandomMatchUp():
    paths = allPrograms()
    while len(paths) < PlayerCount: paths.append(testCode)
    random.shuffle(paths)
    return paths[:PlayerCount]

def getAllMatchUpsWithFixedSize(programs, n):
    if n > len(programs):
        return
    if n == 0:
        yield []
        return
    for program in programs:
        for matchUp in getAllMatchUpsWithFixedSize(set(programs) - {program}, n - 1):
            yield matchUp + [program]


musToRun = []

class TournamentThread(threading.Thread):
    def __init__(self):
        threading.Thread.__init__(self)

    def run(self):
        global scores, playedGames, musToRun
        while len(musToRun) > 0:
            mu = musToRun.pop()
            d = 0
            ID = 0

            for cs in game(mu):
                _, d, ID, _ = cs

            for i in ID:
                scores[mu[i]] += d

            playedGames += 1


class pwWrapper(BaseModel):
    pw: str


@app.post("/randomGame", response_class=JSONResponse)
def randomGame(wrapper: pwWrapper):
    if wrapper.pw != adminPW:
        return {"ok": False, "error": "Invalid password"}

    mu = getRandomMatchUp()

    if mu is None: return {"names": [], "moves-list": [],  "boards-list": [], "ending": [], "winners": [], "value": "Not enou players"}

    names = [os.path.basename(f).removesuffix(".py") for f in mu]

    boardList = []
    movesList = []
    for gs in game(mu):
        if gs[0]:
            _, ending, winners, value = gs
            return {"names": names, "moves-list": movesList,  "boards-list": boardList, "ending": ending, "winners": winners, "value": value}
        else:
            _, moves, board,  _ = gs
            boardList.append(copy.deepcopy(board))
            movesList.append(moves)
    return {"names": names, "moves-list": movesList,  "boards-list": boardList, "ending": -1, "winner": -1, "value": "unknown error"}

@app.post("/start-tournament", response_class=JSONResponse)
async def startTournament(wrapper: pwWrapper):
    if wrapper.pw != adminPW:
        return {"ok": False, "error": "Invalid password"}
    global scores, playedGames, muCount
    if muCount > playedGames:
        return {"ok": False, "error": "Tournament is still running"}
    programs = allPrograms()
    scores = {p: 0 for p in programs}
    if len(programs) <= 1:
        return {"ok": False, "error": "Too few players"}
    mus = list(getAllMatchUps())*TournamentMultiplier
    shuffle(mus)
    muCount = len(mus)
    playedGames = 0
    global musToRun
    musToRun = mus
    for _ in range(NUM_THREADS):
        TournamentThread().start()

    return {"ok": True}


@app.get("/tournament", response_class=JSONResponse)
async def tournament():
    return {
        "scores": {os.path.basename(f).removesuffix(".py"): s for f, s in scores.items()},
        "played": playedGames,
        "games": muCount,
    }


@app.get("/tournamentDisplay", response_class=HTMLResponse)
async def tournamentDisplay():
    with open("./html/tournament.html") as f:
        return f.read()


@app.get("/favicon.ico")
async def favicon():
    def iterfile():
        with open("./assets/favicon.ico", mode="rb") as file_like:
            yield from file_like

    return StreamingResponse(iterfile(), media_type="ico")


for name in os.listdir(examplesDir):
    fn = os.path.join(examplesDir, name)
    if os.path.isfile(fn):
        @app.get("/example/"+name)
        async def getExample(fn = fn):
            def iterfile():
                with open(fn, mode="rb") as file_like:
                    yield from file_like

            return StreamingResponse(iterfile(), media_type="py")


@app.post("/validatePW", response_class=JSONResponse)
async def validatePW(wrapper: pwWrapper):
    return wrapper.pw == adminPW


@app.get("/admin", response_class=HTMLResponse)
async def admin():
    with open("./html/admin.html") as f:
        return f.read()


def pwHash(pw):
    return sha256(pw.encode()).hexdigest()

def saveTeams():
    with open(teamsJsonPath, "w") as f:
        json.dump(teams, f)

def deleteTeamSubmissions(team):
    paths = [
        f"./executable-submissions/{team}",
        f"./cpp-submissions/{team}.cpp",
        f"./python-submissions/{team}.py",
    ]
    for p in paths:
        if os.path.exists(p):
            os.remove(p)

class pwTeamWrapper(BaseModel):
    pw: str
    teamName: str

@app.post("/createTeam", response_class=JSONResponse)
async def createTeam(wrapper: pwTeamWrapper):
    if wrapper.pw != adminPW:
        return {"ok": False, "error": "Invalid password"}
    global teams
    if wrapper.teamName in teams:
        return {"ok": False, "error": "Team already exists"}
    if wrapper.teamName is None or wrapper.teamName == "" or wrapper.teamName.endswith(".temp") or wrapper.teamName.endswith(".py"):
        return {"ok": False, "error": "This team name is not valid."}
    teamPW = "".join([random.choice(string.ascii_letters + string.digits) for _ in range(8)])
    h = pwHash(teamPW)
    teams[wrapper.teamName] = h
    saveTeams()
    return {"ok": True, "pw": teamPW}


@app.post("/removeTeam", response_class=JSONResponse)
async def removeTeam(wrapper: pwTeamWrapper):
    if wrapper.pw != adminPW:
        return {"ok": False, "error": "Invalid password"}
    global teams
    if wrapper.teamName not in teams:
        return {"ok": False, "error": "Team doesn't exist"}
    del teams[wrapper.teamName]
    saveTeams()
    deleteTeamSubmissions(wrapper.teamName)
    return {"ok": True}

class pwMultWrapper(BaseModel):
    pw: str
    multiplier: int

@app.post("/setTournamentMultiplier", response_class=JSONResponse)
async def setTournamentMultiplier(wrapper: pwMultWrapper):
    if wrapper.pw != adminPW:
        return {"ok": False, "error": "Invalid password"}
    global TournamentMultiplier
    if not (1 <= wrapper.multiplier <= 200):
        return {"ok": False, "error": "TournamentMultiplier as to be in [1,200]"}
    TournamentMultiplier = wrapper.multiplier
    return {"ok": True}

@app.get("/getTournamentMultiplier", response_class=JSONResponse)
async def getTournamentMultiplier():
    return TournamentMultiplier

@app.get("/teams", response_class=JSONResponse)
async def getTeams():
    return list(teams.keys())

SSL = False

if __name__ == "__main__":
    if SSL:
        uvicorn.run("main:app", host="0.0.0.0", port=int(input("Port: ")),
                    ssl_keyfile="./ssl-key.pem",
                    ssl_certfile="./ssl-cert.pem",
                    ssl_cert_reqs=ssl.CERT_REQUIRED,
                    ssl_ca_certs="./ssl-ca.pem")
    else:
        uvicorn.run("main:app", host="127.0.0.1", port=int(input("Port: ")))
else:
    print(f"The admin password is: {adminPW}")
    with open("./adminPW.txt", "w") as f:
        f.write(adminPW)
