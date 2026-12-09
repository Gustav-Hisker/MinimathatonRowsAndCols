from random import randrange, choice

BoardSize = 16

board = [[0 for _ in range(BoardSize)] for _ in range(BoardSize)]

def readBoard():
    global board
    for y in range(BoardSize):
        board[y] = list(map(int, input().strip().split()))


while True:
    readBoard()

    print(choice(("c","r")),randrange(0,BoardSize))

