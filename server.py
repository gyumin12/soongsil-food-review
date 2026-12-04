"""숭실한끼 실행 진입점: python server.py → http://127.0.0.1:4173"""
import logging
import os
import socket
import sys

from werkzeug.serving import run_simple

from hankki_server import create_app

HOST = '127.0.0.1'


def main():
    port = int(os.environ.get('PORT') or 4173)
    try:
        app = create_app()
    except Exception as error:  # 데이터 파일 손상 등
        print('서버를 시작하지 못했습니다.', error)
        return 1

    # 포트가 이미 사용 중인지 먼저 확인합니다.
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind((HOST, port))
    except OSError:
        print('포트 %d가 사용 중입니다. 이전 실행 창을 닫고 다시 실행해주세요.' % port)
        return 1
    finally:
        probe.close()

    # Flask 개발 서버의 요청 로그와 경고 문구는 숨기고 접속 주소만 보여줍니다.
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    print('Local: http://%s:%d' % (HOST, port), flush=True)
    run_simple(HOST, port, app, threaded=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
