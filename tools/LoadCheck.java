import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.Callable;

/**
 * Loads S1 savegames with Serflings' own loader and writes them back with
 * Serflings' own saver, so the result can be diffed against the input.
 *
 * Usage (from the serflings directory):
 *   java -cp "lib/*;../tools" LoadCheck <outDir> SAVE.DS [...]
 * For input #i the re-saved file is <outDir>/SAVE<i>.DS.
 */
public class LoadCheck {
    public static void main(String[] args) throws Exception {
        Path outDir = Path.of(args[0]).toAbsolutePath();
        Files.createDirectories(outDir);
        Class<?> loader = Class.forName("net.simpleguide.game.serflings.q.a.c");
        Class<?> gameCls = Class.forName("net.simpleguide.game.serflings.c");
        Class<?> slotsCls = Class.forName("net.simpleguide.game.serflings.q.c.a");
        Class<?> saverCls = Class.forName("net.simpleguide.game.serflings.q.a.e");
        Constructor<?> loadCtor = loader.getConstructor(slotsCls, int.class);
        Constructor<?> saverCtor = saverCls.getConstructor(slotsCls, int.class, gameCls);
        Field c = slotsCls.getField("c");
        Path inDir = Files.createTempDirectory("s1load");
        int failed = 0;
        for (int i = 1; i < args.length && i <= 10; i++) {
            String a = args[i];
            try {
                Object ld = loader.getConstructor(java.io.ByteArrayInputStream.class)
                        .newInstance(new java.io.ByteArrayInputStream(Files.readAllBytes(Path.of(a))));
                Object game = loader.getMethod("a").invoke(ld);
                if (game == null) throw new IllegalStateException("loader returned null");
                Object slots = slotsCls.getConstructor().newInstance();
                c.set(slots, outDir);
                Callable<?> saver = (Callable<?>) saverCtor.newInstance(slots, i - 1, game);
                saver.call();
                System.out.println("OK   " + a + " -> " + outDir.resolve("SAVE" + (i - 1) + ".DS"));
            } catch (Throwable e) {
                failed++;
                Throwable t = e instanceof java.lang.reflect.InvocationTargetException ? e.getCause() : e;
                System.out.println("FAIL " + a + "  " + t);
                t.printStackTrace(System.out);
            }
        }
        System.exit(failed == 0 ? 0 : 1);
    }
}
