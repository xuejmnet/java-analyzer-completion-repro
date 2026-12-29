package repro;

import com.easy.query.api.proxy.client.EasyEntityQuery;
import com.easy.query.core.proxy.AbstractProxyEntity;
import com.easy.query.core.proxy.ProxyEntityAvailable;

final class User implements ProxyEntityAvailable<User, UserProxy> {
}

final class UserProxy extends AbstractProxyEntity<UserProxy, User> {
    @Override
    public Class<User> getEntityClass() {
        return User.class;
    }
}

public class Repro {
    public void implicit(EasyEntityQuery client) {
        client.queryable(User.class).where(user -> {
        });
    }

    public void explicitWitness(EasyEntityQuery client) {
        client.<UserProxy, User>queryable(User.class).where(user -> {
        });
    }
}
