"""Opt-in placeholder pool; never silently populates a formal activity."""
from .database import config, log, run, write
from .services import insert_blessing


def main():
    with write() as c:
        if config(c)['status'] != 'NOT_STARTED':
            raise SystemExit('Placeholder pool can only be created before the activity starts.')
        if run(c, 'SELECT COUNT(*) FROM blessings').scalar_one():
            raise SystemExit('The pool is not empty; refusing to mix demo and formal content.')
        messages = ['愿你每天都能遇见一点小美好。', '愿你带着勇气，慢慢走向喜欢的生活。',
                    '不必急着赶路，沿途也有属于你的花。', '愿你被温柔以待，也拥有坚定的力量。',
                    '今天也请记得，你已经做得很棒了。', '愿每一次出发，都能遇见新的希望。',
                    '请相信，属于你的光正在慢慢靠近。', '愿你有仰望星空的浪漫，也有踏实生活的勇气。',
                    '愿疲惫的时候，总有人给你一个温暖的拥抱。', '愿你的明天，比今天多一点点快乐。']
        for n in range(300):
            insert_blessing(c, f'【占位祝福 {n+1:03d}】{messages[n % len(messages)]}',
                            '占位赠送者', 'HIDDEN' if n < 30 else 'NORMAL', 'MANUAL')
        log(c, 'DEMO_POOL_CREATE', detail='300 placeholder blessings, including 30 hidden; replace before formal use')
    print('Created 300 clearly labeled placeholder blessings. Replace them before formal use.')


if __name__ == '__main__':
    main()
