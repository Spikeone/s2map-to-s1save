import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.Callable;

/**
 * Experimental: load a save, run the Serflings game logic headless for N calls
 * of a no-arg method, and save the result.
 * Usage: java -cp "lib/*;../tools" TickRun in.DS outDir method iterations
 */
public class TickRun {
    public static void main(String[] args) throws Exception {
        Class<?> loader = Class.forName("net.simpleguide.game.serflings.q.a.c");
        Class<?> stateCls = Class.forName("net.simpleguide.game.serflings.c");
        Class<?> gameCls = Class.forName("net.simpleguide.game.serflings.a");
        Class<?> slotsCls = Class.forName("net.simpleguide.game.serflings.q.c.a");
        Class<?> saverCls = Class.forName("net.simpleguide.game.serflings.q.a.e");
        Object ld = loader.getConstructor(java.io.ByteArrayInputStream.class)
                .newInstance(new java.io.ByteArrayInputStream(Files.readAllBytes(Path.of(args[0]))));
        Object state = loader.getMethod("a").invoke(ld);
        // network layer singleton (normally created by the UI): local, unconnected
        Class<?> net = Class.forName("net.simpleguide.a.a.h.h");
        Field nf = net.getDeclaredField("a");
        nf.setAccessible(true);
        if (nf.get(null) == null) {
            Class<?> iCls = Class.forName("net.simpleguide.a.a.h.i");
            Class<?> pCls = Class.forName("net.simpleguide.a.a.h.p");
            Class<?> lCls = Class.forName("net.simpleguide.a.a.h.l");
            Object i = iCls.getConstructor().newInstance();
            Object p = pCls.getConstructor(iCls, lCls, int.class, int.class).newInstance(i, null, 0, 1);
            pCls.getMethod("a", boolean.class).invoke(p, true);
            Field bf = iCls.getDeclaredField("b");
            bf.setAccessible(true);
            bf.set(i, p);
            nf.set(null, i);
        }
        Constructor<?> gc = gameCls.getDeclaredConstructor(stateCls);
        gc.setAccessible(true);
        Object game = gc.newInstance(state);
        // UI singleton: only its "local player" field is read by the game logic
        Class<?> tCls = Class.forName("net.simpleguide.game.serflings.t");
        Field uf = Class.forName("sun.misc.Unsafe").getDeclaredField("theUnsafe");
        uf.setAccessible(true);
        Object unsafe = uf.get(null);
        Object ui = unsafe.getClass().getMethod("allocateInstance", Class.class).invoke(unsafe, tCls);
        Field players = stateCls.getDeclaredField("M");
        players.setAccessible(true);
        Field tu = tCls.getDeclaredField("u");
        tu.setAccessible(true);
        tu.set(ui, java.lang.reflect.Array.get(players.get(state), 0));
        Field ta = tCls.getDeclaredField("A");
        ta.setAccessible(true);
        ta.set(null, ui);
        for (String timer : new String[]{"X", "Y"}) {   // save reminders (need the UI)
            Field t = gameCls.getDeclaredField(timer);
            t.setAccessible(true);
            t.setInt(game, -1);
        }
        Method m = gameCls.getDeclaredMethod(args[2]);
        m.setAccessible(true);
        int n = Integer.parseInt(args[3]);
        Object last = null;
        for (int i = 0; i < n; i++) last = m.invoke(game);
        System.out.println("ran " + n + " x " + args[2] + " last=" + last);
        Field w = gameCls.getField("w");
        Object st = w.get(game);
        Object slots = slotsCls.getConstructor().newInstance();
        slotsCls.getField("c").set(slots, Path.of(args[1]).toAbsolutePath());
        Files.createDirectories(Path.of(args[1]));
        ((Callable<?>) saverCls.getConstructor(slotsCls, int.class, stateCls).newInstance(slots, 0, st)).call();
        System.out.println("saved");
        System.exit(0);
    }
}
