import asyncio, sys, os, time, hmac, hashlib, struct, os as _os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'xpb'))

from dbus_next.aio import MessageBus
from dbus_next import BusType, Message
from dbus_next.service import ServiceInterface, method
from bleak import BleakClient, BleakScanner
from xiaomi_pb2 import Command
from xiaomi import wear_account_pb2 as acct
from xiaomi import wear_fitness_pb2 as fit

AGENT_PATH = '/org/hermes/btagent'

class Agent(ServiceInterface):
    def __init__(self): super().__init__('org.bluez.Agent1')
    @method()
    def Release(self): pass
    @method()
    def RequestPinCode(self, device: 'o') -> 's': return '0000'
    @method()
    def DisplayPinCode(self, device: 'o', pincode: 's'): pass
    @method()
    def RequestPasskey(self, device: 'o') -> 'u': return 0
    @method()
    def DisplayPasskey(self, device: 'o', passkey: 'u', entered: 'q'): pass
    @method()
    def RequestConfirmation(self, device: 'o', passkey: 'u'): print('AGENT confirm')
    @method()
    def RequestAuthorization(self, device: 'o'): print('AGENT auth')
    @method()
    def AuthorizeService(self, device: 'o', uuid: 's'): pass
    @method()
    def Cancel(self): pass

async def setup_agent():
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    bus.export(AGENT_PATH, Agent())
    for member, sig, body in [('RegisterAgent', 'os', [AGENT_PATH, 'NoInputNoOutput']),
                              ('RequestDefaultAgent', 'o', [AGENT_PATH])]:
        await bus.call(Message(destination='org.bluez', path='/org/bluez',
                               interface='org.bluez.AgentManager1',
                               member=member, signature=sig, body=body))
    return bus

ADDR = "D0:62:2C:F8:FA:7D"
CHAR_RX = "00000051-0000-1000-8000-00805f9b34fb"
CHAR_TX = "00000052-0000-1000-8000-00805f9b34fb"

def load_key():
    for line in open(os.path.join(os.path.dirname(__file__), 'wlog', 'band8_keys_v2.txt')):
        if line.startswith('encryptKey='):
            return bytes.fromhex(line.strip().split('=', 1)[1])
    raise SystemExit('no key')

def hmac256(k, d): return hmac.new(k, d, hashlib.sha256).digest()

def step3_hmac(secret, phone_nonce, watch_nonce):
    hk = hmac256(phone_nonce + watch_nonce, secret)
    out = b''; tmp = b''; b = 1
    while len(out) < 64:
        tmp = hmac.new(hk, tmp + b'miwear-auth' + bytes([b]), hashlib.sha256).digest()
        out += tmp; b += 1
    return out[:64]

from cryptography.hazmat.primitives.ciphers.aead import AESCCM
def ccm_enc(k, n, d): return AESCCM(k, tag_length=4).encrypt(n, d, None)
def ccm_dec(k, n, d): return AESCCM(k, tag_length=4).decrypt(n, d, None)

class V1:
    def __init__(self, c):
        self.c = c
        self.secret = load_key()
        self.phone_nonce = _os.urandom(16)
        self.enc_ready = False
        self.enc_key = self.dec_key = self.enc_nonce = self.dec_nonce = None
        self.enc_idx = 1
        self.auth_ok = asyncio.Event()
        self.raw_batches = 0
        self.gyro_batches = 0
        self.total_accel = 0
        self.total_gyro = 0
        self.first_batch_info = None
        self.open_requests = 0

    async def write_raw(self, b):
        await self.c.write_gatt_char(CHAR_TX, b, response=False)

    async def send_cmd(self, cmd: Command):
        b = cmd.SerializeToString()
        if self.enc_ready:
            idx = self.enc_idx; self.enc_idx += 1
            nonce = self.enc_nonce + b'\x00' * 4 + struct.pack('<I', idx)
            frame = struct.pack('<HBBH', 0, 2, 1, idx) + ccm_enc(self.enc_key, nonce, b)
        else:
            frame = struct.pack('<HBB', 0, 2, 2) + b
        await self.write_raw(frame)

    async def ack(self):
        await self.c.write_gatt_char(CHAR_RX, bytes([0, 0, 3, 0]), response=False)

    def on_notify(self, sender, data: bytearray):
        asyncio.ensure_future(self.handle(bytes(data)))

    async def handle(self, data):
        try:
            await self._handle(data)
        except Exception:
            import traceback; traceback.print_exc()

    async def _handle(self, data):
        if data[:2] != b'\x00\x00': return
        typ = data[2]
        if typ != 2: return
        await self.ack()
        enc = data[3]; payload = data[4:]
        if enc == 1:
            payload = ccm_dec(self.dec_key, self.dec_nonce + b'\x00' * 8, payload)
        cmd = Command(); cmd.ParseFromString(payload)
        if cmd.type == 1 and cmd.subtype == 26:
            dv = cmd.auth.deviceVerify
            wn = bytes(dv.nonce); wh = bytes(dv.hmac)
            s = step3_hmac(self.secret, self.phone_nonce, wn)
            self.dec_key, self.enc_key = s[0:16], s[16:32]
            self.dec_nonce, self.enc_nonce = s[32:36], s[36:40]
            if hmac256(self.dec_key, wn + self.phone_nonce) != wh:
                print('key mismatch'); return
            info = acct.CompanionDevice(unknown1=0, phoneApiLevel=33.0, phoneName='Linux', unknown3=224, region='TW')
            c = Command(type=1, subtype=27)
            c.auth.appConfirm.encryptedNonces = hmac256(self.enc_key, self.phone_nonce + wn)
            c.auth.appConfirm.encryptedDeviceInfo = ccm_enc(self.enc_key, self.enc_nonce + b'\x00' * 8, info.SerializeToString())
            await self.send_cmd(c)
        elif cmd.type == 1 and cmd.subtype == 27:
            self.enc_ready = True
            print('AUTH OK')
            self.auth_ok.set()
        elif cmd.type == 8 and cmd.subtype == 30:
            # workout open request from band
            w = cmd.health.workoutOpenWatch
            self.open_requests += 1
            print('BAND workoutOpenWatch sport=%s proto=%s len=%s' % (w.sport, w.supportedVersions if hasattr(w,'supportedVersions') else '?', len(payload)))
            if self.open_requests <= 3:
                r = Command(type=8, subtype=30)
                r.health.workoutOpenReply.code = 0
                r.health.workoutOpenReply.selectedVersion = 2
                r.health.workoutOpenReply.gpsAccuracy = 2
                await self.send_cmd(r)
                print('  -> replied OPEN OK v2')
        elif cmd.type == 8 and cmd.subtype == 53:
            b = cmd.health.rawSensorBatch
            self.raw_batches += 1
            na, ng = len(b.accel), len(b.gyro)
            self.total_accel += na; self.total_gyro += ng
            if ng: self.gyro_batches += 1
            if self.first_batch_info is None:
                self.first_batch_info = (na, ng)
                if na:
                    a = b.accel[0]
                    print('first accel sample: x=%.3f y=%.3f z=%.3f ts=%s' % (a.x, a.y, a.z, a.timestamp))
                if ng:
                    g = b.gyro[0]
                    print('first GYRO sample: x=%.3f y=%.3f z=%.3f ts=%s' % (g.x, g.y, g.z, g.timestamp))
            if self.raw_batches in (1, 10, 50):
                print('batch#%d accel=%d gyro=%d' % (self.raw_batches, na, ng))
        elif cmd.type == 8 and cmd.subtype == 50:
            pass
        else:
            print('cmd type=%s subtype=%s len=%s' % (cmd.type, cmd.subtype, len(payload)))
        # also print unknown subcommands for health

    def tz_hours_now(self):
        return 8  # Taiwan +8

async def main():
    bus = await setup_agent()
    d = await BleakScanner.find_device_by_address(ADDR, timeout=20)
    if not d:
        print('band not found (connected to phone?)'); return
    async with BleakClient(d, timeout=30) as c:
        try: await c._backend._acquire_mtu()
        except Exception: pass
        print('connected mtu', c.mtu_size)
        v = V1(c)
        await c.start_notify(CHAR_RX, v.on_notify)
        await c.start_notify(CHAR_TX, lambda *a: None)
        c1 = Command(type=1, subtype=26)
        c1.auth.appVerify.nonce = v.phone_nonce
        await v.send_cmd(c1)
        await asyncio.wait_for(v.auth_ok.wait(), 20)
        await asyncio.sleep(0.5)
        tzq = 8 * 4  # +8h in quarter hours

        def status_cmd(status, supported=3):
            cc = Command(type=8, subtype=26)
            w = cc.health.workoutStatusWatch
            w.timestamp = int(time.time())
            w.sportInfo.tzOffsetQuarterHours = tzq
            w.sport = 810
            w.status = status
            w.supportedVersions = supported
            return cc

        # close any leftover synthetic workout first, then start
        await v.send_cmd(status_cmd(3)); print('sent FINISH (cleanup)')
        await asyncio.sleep(0.6)
        await v.send_cmd(status_cmd(0)); print('sent START sport=810')
        # realtime HR stream on (as GB does for SaA)
        await v.send_cmd(Command(type=8, subtype=45)); print('sent REALTIME_STATS_START(45)')
        t0 = time.time()
        i = 0
        while time.time() - t0 < 20:
            await asyncio.sleep(1)
            i += 1
            # push phone workout stats (subtype 49) as GB does every second
            st = Command(type=8, subtype=49)
            st.health.workoutStatsPhone.durationSeconds = int(time.time()-t0)
            st.health.workoutStatsPhone.heartRate = 255
            st.health.workoutStatsPhone.calories = 0
            st.health.workoutStatsPhone.distance = 0
            await v.send_cmd(st)
            if i % 5 == 0:
                print('t=%.0fs raw_batches=%d accel=%d gyro=%d gyro_batches=%d opens=%d' % (
                    time.time()-t0, v.raw_batches, v.total_accel, v.total_gyro, v.gyro_batches, v.open_requests))
        # stop
        await v.send_cmd(status_cmd(1)); await asyncio.sleep(0.6)
        await v.send_cmd(status_cmd(3)); print('sent PAUSE+FINISH')
        await asyncio.sleep(1)
        await c.disconnect()
    print('RESULT first_batch(accel,gyro)=', v.first_batch_info, 'gyro_batches=', v.gyro_batches, 'total_gyro=', v.total_gyro)

asyncio.run(main())
