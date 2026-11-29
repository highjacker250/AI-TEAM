#!/usr/bin/env python3
"""
Classic Snake Game - Terminal Edition
Works great in Termux!
Controls: Arrow keys / WASD to move, Q to quit, P to pause
"""

import curses
import random
import time


class SnakeGame:
    def __init__(self, stdscr):
        self.stdscr = stdscr
        self.height, self.width = stdscr.getmaxyx()
        self.height -= 2  # Leave room for score bar
        self.width -= 2   # Leave room for border

        # Game state
        self.snake = [(self.height // 2, self.width // 2)]
        self.direction = (0, 1)  # Start moving right
        self.next_direction = (0, 1)
        self.food = None
        self.score = 0
        self.high_score = self.load_high_score()
        self.paused = False
        self.game_over = False
        self.speed = 0.12  # Seconds per frame

        # Colors
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_GREEN, -1)    # Snake
        curses.init_pair(2, curses.COLOR_RED, -1)      # Food
        curses.init_pair(3, curses.COLOR_YELLOW, -1)   # Score
        curses.init_pair(4, curses.COLOR_CYAN, -1)     # Border
        curses.init_pair(5, curses.COLOR_MAGENTA, -1)  # Game over

        self.setup()
        self.spawn_food()

    def setup(self):
        curses.curs_set(0)          # Hide cursor
        self.stdscr.nodelay(True)   # Non-blocking input
        self.stdscr.keypad(True)    # Enable arrow keys
        curses.noecho()

    def load_high_score(self):
        try:
            with open('.snake_highscore', 'r') as f:
                return int(f.read().strip())
        except:
            return 0

    def save_high_score(self):
        try:
            with open('.snake_highscore', 'w') as f:
                f.write(str(self.high_score))
        except:
            pass

    def spawn_food(self):
        while True:
            y = random.randint(1, self.height - 2)
            x = random.randint(1, self.width - 2)
            if (y, x) not in self.snake:
                self.food = (y, x)
                break

    def handle_input(self):
        key = self.stdscr.getch()
        if key == -1:
            return

        # Movement keys
        if key in (curses.KEY_UP, ord('w'), ord('W')) and self.direction != (1, 0):
            self.next_direction = (-1, 0)
        elif key in (curses.KEY_DOWN, ord('s'), ord('S')) and self.direction != (-1, 0):
            self.next_direction = (1, 0)
        elif key in (curses.KEY_LEFT, ord('a'), ord('A')) and self.direction != (0, 1):
            self.next_direction = (0, -1)
        elif key in (curses.KEY_RIGHT, ord('d'), ord('D')) and self.direction != (0, -1):
            self.next_direction = (0, 1)
        elif key in (ord('p'), ord('P')):
            self.paused = not self.paused
        elif key in (ord('q'), ord('Q'), 27):  # Q or ESC
            self.game_over = True
        elif key in (ord('r'), ord('R')) and self.game_over:
            self.restart()
        elif key == ord(' ') and self.game_over:
            self.restart()

    def restart(self):
        self.snake = [(self.height // 2, self.width // 2)]
        self.direction = (0, 1)
        self.next_direction = (0, 1)
        self.score = 0
        self.paused = False
        self.game_over = False
        self.speed = 0.12
        self.spawn_food()

    def update(self):
        if self.paused or self.game_over:
            return

        self.direction = self.next_direction
        head_y, head_x = self.snake[0]
        dy, dx = self.direction
        new_head = (head_y + dy, head_x + dx)

        # Wall collision
        if (new_head[0] <= 0 or new_head[0] >= self.height - 1 or
            new_head[1] <= 0 or new_head[1] >= self.width - 1):
            self.game_over = True
            return

        # Self collision
        if new_head in self.snake:
            self.game_over = True
            return

        self.snake.insert(0, new_head)

        # Food collision
        if new_head == self.food:
            self.score += 10
            if self.score > self.high_score:
                self.high_score = self.score
                self.save_high_score()
            self.spawn_food()
            # Speed up slightly every 5 foods
            if self.score % 50 == 0:
                self.speed = max(0.05, self.speed - 0.01)
        else:
            self.snake.pop()

    def draw(self):
        self.stdscr.clear()

        # Draw border
        for y in range(self.height):
            self.stdscr.addch(y, 0, '│', curses.color_pair(4))
            self.stdscr.addch(y, self.width - 1, '│', curses.color_pair(4))
        for x in range(self.width):
            self.stdscr.addch(0, x, '─', curses.color_pair(4))
            self.stdscr.addch(self.height - 1, x, '─', curses.color_pair(4))
        # Corners
        self.stdscr.addch(0, 0, '┌', curses.color_pair(4))
        self.stdscr.addch(0, self.width - 1, '┐', curses.color_pair(4))
        self.stdscr.addch(self.height - 1, 0, '└', curses.color_pair(4))
        self.stdscr.addch(self.height - 1, self.width - 1, '┘', curses.color_pair(4))

        # Draw snake
        for i, (y, x) in enumerate(self.snake):
            if i == 0:
                # Head with direction indicator
                if self.direction == (-1, 0):
                    char = '▲'
                elif self.direction == (1, 0):
                    char = '▼'
                elif self.direction == (0, -1):
                    char = '◀'
                else:
                    char = '▶'
                self.stdscr.addch(y, x, char, curses.color_pair(1) | curses.A_BOLD)
            else:
                self.stdscr.addch(y, x, '█', curses.color_pair(1))

        # Draw food
        if self.food:
            fy, fx = self.food
            self.stdscr.addch(fy, fx, '◆', curses.color_pair(2) | curses.A_BOLD)

        # Draw score bar
        score_text = f" Score: {self.score}  High: {self.high_score}  Length: {len(self.snake)} "
        if self.paused:
            score_text += "  ⏸ PAUSED (P to resume) "
        self.stdscr.addstr(self.height, 0, score_text.ljust(self.width), curses.color_pair(3) | curses.A_REVERSE)

        # Game over screen
        if self.game_over:
            self.draw_game_over()

        self.stdscr.refresh()

    def draw_game_over(self):
        # Semi-transparent overlay
        overlay_y = self.height // 2 - 4
        overlay_x = self.width // 2 - 15
        for i, line in enumerate([
            "╔═════════════════════════╗",
            "║       GAME OVER!        ║",
            "╠═════════════════════════╣",
            f"║   Final Score: {self.score:>6}     ║",
            f"║   High Score:  {self.high_score:>6}     ║",
            f"║   Length:      {len(self.snake):>6}     ║",
            "╠═════════════════════════╣",
            "║  Press SPACE to restart ║",
            "║  Press Q to quit        ║",
            "╚═════════════════════════╝",
        ]):
            self.stdscr.addstr(overlay_y + i, overlay_x, line, curses.color_pair(5) | curses.A_BOLD)

    def run(self):
        last_time = time.time()
        while not self.game_over:
            self.handle_input()
            current_time = time.time()

            if current_time - last_time >= self.speed:
                self.update()
                last_time = current_time

            self.draw()
            time.sleep(0.01)  # Small sleep to prevent CPU spinning


def main(stdscr):
    game = SnakeGame(stdscr)
    game.run()


if __name__ == '__main__':
    curses.wrapper(main)