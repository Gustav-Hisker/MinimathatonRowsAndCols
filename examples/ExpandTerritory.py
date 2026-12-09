from random import choice

BoardSize = 16

board = [[0 for _ in range(BoardSize)] for _ in range(BoardSize)]

def readBoard():
    global board
    for y in range(BoardSize):
        board[y] = list(map(int, input().strip().split()))

def hasColoredNeighbours(x,y,color):
    for nx, ny in ((x, y + 1), (x, y - 1), (x - 1, y), (x + 1, y)):
        if not (0 <= nx < BoardSize and 0 <= ny < BoardSize): continue
        if board[ny][nx] == color:
            return True
    return False

def rateMove(m,n):
    rate = 0
    for i in range(BoardSize):
        if m == "r":
            if board[n][i] == 0 and hasColoredNeighbours(i,n,1):
                rate += 1
        else:
            if board[i][n] == 0 and hasColoredNeighbours(n,i,1):
                rate += 1
    return rate

def findBestRatedMoves():
    allMoves = [("r",n) for n in range(BoardSize)] + [("c",n) for n in range(BoardSize)]
    bestMoves = []
    bestRate = 0
    for m,n in allMoves:
        rate = rateMove(m,n)
        if rate == bestRate:
            bestMoves.append((m,n))
        elif rate > bestRate:
            bestRate = rate
            bestMoves = [(m,n)]
    return bestMoves

while True:
    readBoard()

    bestRatedMoves = findBestRatedMoves()
    chosenMove = choice(bestRatedMoves)
    m,n = chosenMove
    print(m,n)